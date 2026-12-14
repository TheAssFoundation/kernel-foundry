// SPDX-License-Identifier: GPL-2.0-only
use serde_json::Value;
use std::{
    fs,
    os::unix::fs::symlink,
    path::Path,
    process::{Command, Output},
};

fn foundry(dir: &Path, args: &[&str], ok: bool) -> Output {
    let out = Command::new(env!("CARGO_BIN_EXE_kernel-foundry"))
        .current_dir(dir)
        .args(args)
        .output()
        .unwrap();
    assert_eq!(
        out.status.success(),
        ok,
        "{args:?}: {}",
        String::from_utf8_lossy(&out.stderr)
    );
    out
}

fn json(path: &Path) -> Value {
    serde_json::from_slice(&fs::read(path).unwrap()).unwrap()
}

#[test]
fn tracks_files_outside_config_and_invalidates_transitive_users() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    let root = dir.join("kernel");
    fs::create_dir(&root).unwrap();
    fs::write(root.join("a.h"), "#define BITS 32\n").unwrap();
    fs::write(root.join("b.h"), "#include \"a.h\"\n").unwrap();
    fs::write(root.join("unit.c"), "#include \"b.h\"\n").unwrap();
    fs::write(root.join("unrecognized.in"), [0, 255, 42]).unwrap();
    symlink("..", root.join("up")).unwrap();
    let output = foundry(dir, &["inventory", "kernel", "first"], true);
    let summary: Value = serde_json::from_slice(&output.stdout).unwrap();
    assert_eq!(summary["files"], 5);
    assert_eq!(summary["languages"]["symlink"], 1);
    foundry(dir, &["inventory", "kernel", "kernel/unsafe"], false);
    fs::write(root.join("a.h"), "#define BITS 64\n").unwrap();
    foundry(dir, &["inventory", "kernel", "second"], true);
    let output = foundry(dir, &["changes", "first", "second"], true);
    let diff: Value = serde_json::from_slice(&output.stdout).unwrap();
    assert_eq!(diff["changed"], serde_json::json!(["a.h"]));
    assert_eq!(
        diff["possibly_affected"],
        serde_json::json!(["a.h", "b.h", "unit.c"])
    );
    let stale = fs::read_to_string(dir.join("second"))
        .unwrap()
        .replace("unit.c", "else.c");
    fs::write(dir.join("edited"), stale).unwrap();
    foundry(dir, &["changes", "first", "edited"], false);
}

#[test]
fn reconstructed_static_calls_keep_wrapping_and_abi() {
    let tmp = tempfile::tempdir().unwrap();
    let d = tmp.path();
    let c = "static unsigned mix(unsigned a){return a*31u+7u;}\nunsigned join(unsigned a,unsigned b){return mix(a)^mix(b);}";
    fs::write(d.join("f.c"), c).unwrap();
    foundry(d, &["convert", "out", "f.c"], true);
    let manifest = json(&d.join("out/candidate.json"));
    assert_eq!(
        manifest["units"][0]["functions"][1]["calls"],
        serde_json::json!(["mix", "mix"])
    );
    assert_eq!(manifest["abi_symbols"], serde_json::json!(["join"]));
    assert_eq!(manifest["promotable"], false);
    let src = fs::read_to_string(d.join("out/candidate.rs")).unwrap();
    assert!(src.contains("forbid(unsafe_code)") && !src.contains("unsafe fn"));
    // Check a known independent vector including unsigned wraparound.
    fs::write(d.join("test.c"),"extern unsigned join(unsigned,unsigned);\nint main(void){return join(~0u,0u)!=0xffffffefu;}").unwrap();
    assert!(
        Command::new("gcc")
            .current_dir(d)
            .args(["-no-pie", "test.c", "out/candidate.o", "-o", "test"])
            .status()
            .unwrap()
            .success()
    );
    assert!(Command::new(d.join("test")).status().unwrap().success());
    foundry(d, &["convert", "out", "f.c"], false);
    fs::write(
        d.join("f.c"),
        "unsigned join(unsigned a,unsigned b){return 0;}",
    )
    .unwrap();
    let err = foundry(d, &["verify", "out", "receipt"], false);
    assert!(String::from_utf8_lossy(&err.stderr).contains("input changed"));
    fs::write(d.join("f.c"), c).unwrap();
    fs::write(d.join("out/raw/0.rs"), "// stale draft").unwrap();
    let err = foundry(d, &["verify", "out", "receipt"], false);
    assert!(String::from_utf8_lossy(&err.stderr).contains("draft changed"));
    assert!(!d.join("receipt").exists());
}

#[test]
fn cross_unit_prototypes_and_linkage_must_agree() {
    let tmp = tempfile::tempdir().unwrap();
    let d = tmp.path();
    fs::write(
        d.join("leaf.c"),
        "unsigned leaf(unsigned v) { return v + 2u; }",
    )
    .unwrap();
    let call = " unsigned go(unsigned v) { return leaf(v); }";
    let args = ["convert", "joined", "leaf.c", "caller.c"];
    for prototype in [
        "extern unsigned leaf(int);",
        "extern unsigned long leaf(unsigned);",
        "extern unsigned leaf(unsigned) __attribute__((ms_abi));",
        "extern unsigned leaf(unsigned) asm(\"other\");",
    ] {
        fs::write(d.join("caller.c"), format!("{prototype}{call}")).unwrap();
        foundry(d, &args, false);
        assert!(!d.join("joined").exists());
    }
    fs::write(
        d.join("caller.c"),
        format!("extern unsigned leaf(unsigned);{call}"),
    )
    .unwrap();
    foundry(d, &args, true);
    let m = json(&d.join("joined/candidate.json"));
    assert_eq!(m["abi_symbols"], serde_json::json!(["go", "leaf"]));
    assert_eq!(
        m["units"][1]["functions"][0]["call_abis"]["leaf"]["result"],
        "u32"
    );
}

#[test]
fn no_foreign_fallback_or_partial_output() {
    let tmp = tempfile::tempdir().unwrap();
    let d = tmp.path();
    fs::write(d.join("good.c"), "unsigned ok(unsigned i){return i+1u;}").unwrap();
    for rejected in [
        "extern unsigned foreign(unsigned); unsigned run(unsigned x){return foreign(x);}",
        "unsigned run(unsigned x){return x?run(x-1):0;}",
        "unsigned run(volatile unsigned *p){return *p;}",
        "unsigned global; unsigned run(unsigned x){return global+x;}",
        "unsigned run(unsigned x){static unsigned n; return n+=x;}",
        "unsigned run(unsigned x){asm volatile(\"\" : \"+r\" (x)); return x;}",
        "unsigned run(unsigned x){return x;} unsigned lost(unsigned *x){return *x;}",
        "unsigned __attribute__((ms_abi)) run(unsigned x){return x;}",
        "unsigned __attribute__((weak)) run(unsigned x){return x;}",
        "unsigned run(char x){return x;}",
    ] {
        fs::write(d.join("bad.c"), rejected).unwrap();
        foundry(d, &["convert", "out", "good.c", "bad.c"], false);
        assert!(!d.join("out").exists());
    }
}

#[test]
fn pointers_are_audited_without_publishing_a_kernel_object() {
    let tmp = tempfile::tempdir().unwrap();
    let d = tmp.path();
    fs::write(
        d.join("ptr.c"),
        "unsigned read_byte(const unsigned char *p){return *p;}",
    )
    .unwrap();
    foundry(d, &["draft", "quarantine", "ptr.c"], true);
    let meta = json(&d.join("quarantine/draft.json"));
    assert_eq!(meta["units"][0]["translation"]["raw_pointers"], 1);
    assert_eq!(meta["units"][0]["translation"]["dereferences"], 1);
    assert!(!d.join("quarantine/candidate.o").exists());
}

#[test]
fn borrow_requires_one_read_per_byte_and_a_linear_immutable_table() {
    let tmp = tempfile::tempdir().unwrap();
    let d = tmp.path();
    let entries = (0..=255)
        .map(|i| i.to_string())
        .collect::<Vec<_>>()
        .join(",");
    let source = format!(
        "typedef unsigned char u8; typedef unsigned long size_t;
        static const u8 transform[256] = {{{entries}}};
        u8 update(u8 state, const u8 *p, size_t len) {{
            while (len--) state = transform[state ^ *p++];
            return state;
        }}"
    );
    fs::write(d.join("fold.c"), &source).unwrap();
    foundry(d, &["borrow", "safe", "fold.c"], true);
    let meta = json(&d.join("safe/borrowed.json"));
    assert_eq!(
        meta["translation"]["mutable_statics"],
        serde_json::json!(["transform"])
    );
    assert_eq!(meta["promotable"], false);
    for invalid in [
        source.replace("*p++", "*++p"),
        source.replace("len--", "--len"),
        source.replace("static const", "static"),
        source.replace("0,1,2,3,", "0,1,2,4,"),
        source.replace("return state;", "return state + 1;"),
        source.replace("const u8 *p", "u8 *p"),
        source.replace("unsigned long size_t", "unsigned int size_t"),
        source.replace("while (len--)", "state++; while (len--)"),
    ] {
        fs::write(d.join("invalid.c"), invalid).unwrap();
        foundry(d, &["borrow", "bad", "invalid.c"], false);
        assert!(!d.join("bad").exists());
    }
}

#[test]
fn configured_fold_accounts_for_headers_and_rejects_source_object_drift() {
    let tmp = tempfile::tempdir().unwrap();
    let d = tmp.path();
    let tree = d.join("tree");
    let build = d.join("build");
    fs::create_dir(&tree).unwrap();
    fs::create_dir(&build).unwrap();
    fs::write(build.join(".config"), "CONFIG_X86_64=y\n").unwrap();
    let table = (0..=255u8)
        .map(|i| i.rotate_left(1).to_string())
        .collect::<Vec<_>>()
        .join(",");
    let mut input = format!(
        r#"# 1 "sample.c"
# 1 "types.h" 1
typedef unsigned long uintptr_t;
typedef unsigned long size_t;
typedef unsigned char byte;
typedef byte u8;
static inline int other(int v) {{return v+1;}}
u8 update(u8, const u8 *, size_t);
# 2 "sample.c" 2
static const u8 transform[256] = {{{table}}};
u8 update(u8 state, const u8 *p, size_t len) {{
    while (len--) state = transform[state ^ *p++];
    return state;
}}
extern typeof(update) update; static void * __attribute__((__used__)) __attribute__((__section__(".discard.addressable"))) __UNIQUE_ID_addressable_update_0 = (void *)(uintptr_t)&update; asm(".section \".export_symbol\",\"a\" ; __export_symbol_update: ; .asciz \"\" ; .ascii \"\" \"\\0\" ; .balign 8 ; .quad update ; .previous");
"#
    );
    for (id, key, value) in [
        (1, "description", "Example"),
        (2, "file", "lib/sample"),
        (3, "license", "GPL"),
    ] {
        input.push_str(&format!(r#"_Static_assert(sizeof("{value}") - 1 == __builtin_strlen("{value}"), "MODULE_INFO(" "{key}" ", ...) contains embedded NUL byte"); static const char __UNIQUE_ID_modinfo_{id}[] __attribute__((__used__)) __attribute__((__section__(".modinfo"))) __attribute__((__aligned__(1))) = "sample" "." "{key}" "=" "{value}";
"#));
    }
    let src = tree.join("sample.c");
    let pre = build.join("sample.i");
    fs::write(&src, &input).unwrap();
    fs::write(&pre, &input).unwrap();
    let flags = [
        "-Os",
        "-m64",
        "-fno-strict-overflow",
        "-fno-pic",
        "-mcmodel=kernel",
        "-fno-asynchronous-unwind-tables",
    ];
    assert!(
        Command::new("gcc")
            .current_dir(&build)
            .args(flags)
            .args(["-c", "-o", "sample.o"])
            .arg(&src)
            .status()
            .unwrap()
            .success()
    );
    for (ext, mode) in [("o", "-c"), ("i", "-E")] {
        let file = format!("sample.{ext}");
        fs::write(
            build.join(format!(".{file}.cmd")),
            format!(
                "savedcmd_{file} := gcc {} {mode} -o {file} {1}\nsource_{file} := {1}\n",
                flags.join(" "),
                src.display()
            ),
        )
        .unwrap();
    }
    foundry(
        d,
        &["inventory", "tree", "inventory", "build/.config"],
        true,
    );
    foundry(d, &["queue", "tree", "build", "queue"], true);
    foundry(d, &["sweep", "inventory", "queue", "report"], true);
    let report = json(&d.join("report/sweep.json"));
    let row = &report["objects"]["sample.o"];
    assert_eq!(row["status"], "borrowed-rust-only", "{row}");
    let group = d.join("report").join(row["directory"].as_str().unwrap());
    let meta = json(&group.join("borrowed.json"));
    assert_eq!(meta["configured"]["declarations"]["outside-fold-inline"], 1);
    assert_eq!(meta["configured"]["declarations"]["primary"], 11);
    assert_eq!(
        meta["configured"]["modinfo"]["__UNIQUE_ID_modinfo_3"],
        "sample.license=GPL"
    );
    assert!(!group.join("candidate.o").exists());
    for (changed, why) in [
        (
            input.replace("0,2,4,6,", "0,2,5,6,"),
            "ELF lookup table differs",
        ),
        (
            input.replace("Example", "Changed"),
            "unexpected ELF module record",
        ),
        (
            input.replace(r#".asciz \"\""#, r#".asciz \"GPL\""#),
            "ELF export class differs",
        ),
        (
            input.replace("static inline int other", "int other"),
            "unsupported header definition",
        ),
        (input.replace("*p++", "*++p"), "unrecognized operation"),
        (
            format!("{input}int skipped(void) {{ return 0; }}\n"),
            "extra primary declaration",
        ),
    ] {
        fs::write(&pre, changed).unwrap();
        let failed = foundry(d, &["borrow", "bad", "build/sample.i"], false);
        let error = String::from_utf8_lossy(&failed.stderr);
        assert!(error.contains(why), "{error}");
        assert!(!d.join("bad").exists());
    }
}

#[test]
fn dependency_queue_never_executes_kbuild_records() {
    let tmp = tempfile::tempdir().unwrap();
    let d = tmp.path();
    let build = d.join("build");
    fs::create_dir(&build).unwrap();
    fs::write(build.join(".config"), "CONFIG_64BIT=y").unwrap();
    for (name, body) in [
        ("leaf", "unsigned leaf(unsigned x){return x;}"),
        (
            "caller",
            "extern unsigned leaf(unsigned); unsigned caller(unsigned n){return leaf(n);}",
        ),
    ] {
        let src = d.join(format!("{name}.c"));
        fs::write(&src, body).unwrap();
        assert!(
            Command::new("gcc")
                .current_dir(&build)
                .arg("-c")
                .arg(&src)
                .status()
                .unwrap()
                .success()
        );
        fs::write(
            build.join(format!(".{name}.o.cmd")),
            format!(
                "savedcmd_{name}.o := touch MUST_NOT_EXIST\nsource_{name}.o := {}\n",
                src.display()
            ),
        )
        .unwrap();
    }
    fs::write(build.join(".missing.o.cmd"), "").unwrap();
    foundry(d, &["queue", ".", "build", "queue.json"], true);
    let q = json(&d.join("queue.json"));
    assert_eq!(q["leaf_order"], serde_json::json!(["leaf.o"]));
    assert_eq!(
        q["objects"]["caller.o"]["depends_on"],
        serde_json::json!(["leaf.o"])
    );
    assert_eq!(q["objects"]["missing.o"]["status"], "missing-object");
    assert!(!build.join("MUST_NOT_EXIST").exists());
}

#[test]
fn sweep_counts_inactive_code_and_rejects_stale_kbuild_artifacts() {
    let tmp = tempfile::tempdir().unwrap();
    let d = tmp.path();
    let kernel = d.join("kernel");
    let build = d.join("build");
    fs::create_dir(&kernel).unwrap();
    fs::create_dir(&build).unwrap();
    let config = build.join(".config");
    fs::write(&config, "CONFIG_X86_64=y\n").unwrap();
    fs::write(kernel.join("inactive.c"), "int other(void){return 42;}").unwrap();
    let src = kernel.join("first.c");
    fs::write(&src, "unsigned first(unsigned x){return x+1u;}").unwrap();
    for (action, ext) in [("-E", "i"), ("-c", "o")] {
        let target = format!("first.{ext}");
        let flags = ["-m64", "-fno-strict-overflow", action, "-o", &target];
        assert!(
            Command::new("gcc")
                .current_dir(&build)
                .args(flags)
                .arg(&src)
                .status()
                .unwrap()
                .success()
        );
        fs::write(
            build.join(format!(".{target}.cmd")),
            format!(
                "savedcmd_{target} := gcc {} {1}\nsource_{target} := {1}\n",
                flags.join(" "),
                src.display()
            ),
        )
        .unwrap();
    }
    foundry(
        d,
        &["inventory", "kernel", "inventory", "build/.config"],
        true,
    );
    foundry(d, &["queue", "kernel", "build", "queue"], true);
    fs::write(build.join("first.o"), b"wrong build").unwrap();
    foundry(d, &["sweep", "inventory", "queue", "result"], true);
    let ledger = json(&d.join("result/sweep.json"));
    assert_eq!(ledger["summary"]["unobserved_c"], 1);
    assert_eq!(
        ledger["objects"]["first.o"]["status"],
        "prerequisite-blocked"
    );
    assert!(
        ledger["objects"]["first.o"]["reason"]
            .as_str()
            .unwrap()
            .contains("object changed")
    );
    assert_eq!(
        fs::read_to_string(d.join("result/coverage.jsonl"))
            .unwrap()
            .lines()
            .count(),
        2
    );
    fs::write(config, "CONFIG_X86_64=y\nCONFIG_SMP=y\n").unwrap();
    let err = foundry(d, &["sweep", "inventory", "queue", "stale"], false);
    assert!(String::from_utf8_lossy(&err.stderr).contains("configuration changed"));
    assert!(!d.join("stale").exists());
}
