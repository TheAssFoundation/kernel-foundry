// SPDX-License-Identifier: GPL-2.0-only
use crate::{
    c2rust,
    lower::{self, Function, children, field},
    parent, sha,
};
use anyhow::{Context, Result, bail, ensure};
use rustix::fs::{CWD, RenameFlags, renameat_with};
use serde::Serialize;
use serde_json::Value as Node;
use std::{
    collections::{BTreeMap, BTreeSet},
    env, fs,
    io::Read,
    path::Path,
    process::{Command, Stdio},
};

// Linux 7.3.8, x86-64 arch/x86/include/asm/bitops.h:284-293 after GCC
// preprocessing. Only the exact reviewed inline bsr implementation qualifies.
const X86_FLS: &str = "866a76a38c837e48da508704b1486a7da8d008b7841c08945ff734fa3e19375b";
pub(crate) const RUST_FLAGS: &[&str] = &[
    "--edition=2024",
    "--target=x86_64-unknown-linux-gnu",
    "--crate-type=lib",
    "--emit=obj",
    "-Cpanic=abort",
    "-Cforce-unwind-tables=no",
    "-Copt-level=3",
    "-Coverflow-checks=off",
    "-Cno-redzone=yes",
    "-Crelocation-model=static",
    "-Ccode-model=kernel",
    "-Cno-vectorize-loops",
    "-Cno-vectorize-slp",
    "-Ccodegen-units=1",
    "-Dwarnings",
];

#[derive(Serialize)]
pub(crate) struct Unit {
    path: String,
    sha256: String,
    header_inline_bodies: BTreeSet<String>,
    pub header_register_declarations: BTreeSet<String>,
    pub functions: Vec<Function>,
    linux_exports: BTreeMap<String, String>,
    primary_definitions: BTreeSet<String>,
    native_substitutions: BTreeMap<String, String>,
    translation: Option<c2rust::Audit>,
}

fn command(cmd: &mut Command) -> Result<String> {
    let out = cmd
        .stderr(Stdio::inherit())
        .output()
        .with_context(|| format!("start {cmd:?}"))?;
    ensure!(out.status.success(), "{cmd:?}: {}", out.status);
    Ok(String::from_utf8(out.stdout)?)
}

pub(crate) fn clang_ast(path: &Path) -> Result<std::process::Child> {
    Ok(Command::new(clang())
        .args([
            "--target=x86_64-unknown-linux-gnu",
            "-nostdinc",
            "-x",
            "cpp-output",
            "-std=gnu11",
            "-fsyntax-only",
            "-Werror=return-type",
            "-Xclang",
            "-ast-dump=json",
        ])
        .arg(path)
        .stdout(Stdio::piped())
        .spawn()?)
}

pub(crate) fn ast(path: &Path) -> Result<Node> {
    const MAX: u64 = 96 * 1024 * 1024;
    let mut child = clang_ast(path)?;
    let mut bytes = vec![];
    let read = child
        .stdout
        .take()
        .context("no AST stream")?
        .take(MAX + 1)
        .read_to_end(&mut bytes);
    let status = child.wait()?;
    ensure!(read? as u64 <= MAX, "AST exceeds the 96 MiB per-unit limit");
    ensure!(status.success(), "Clang rejected input: {status}");
    Ok(serde_json::from_slice(&bytes)?)
}

pub(crate) fn source_range<'a>(src: &'a str, n: &Node) -> Result<&'a str> {
    let begin = n["range"]["begin"]["offset"]
        .as_u64()
        .context("missing range start")? as usize;
    let last = &n["range"]["end"];
    let end = last["offset"].as_u64().context("missing range end")?
        + last["tokLen"].as_u64().context("missing token length")?;
    src.get(begin..end as usize).context("invalid source span")
}

// The preprocessor expands EXPORT_SYMBOL into an address variable and file
// scope assembly. Accept the exact metadata spelling, never arbitrary asm.
pub(crate) fn export(src: &str, n: &Node, definitions: &[&Node]) -> Result<(String, String)> {
    let offset = n["loc"]["offset"]
        .as_u64()
        .context("missing metadata location")? as usize;
    let line = src[src[..offset].rfind('\n').map_or(0, |i| i + 1)..]
        .lines()
        .next()
        .context("metadata line")?;
    for def in definitions {
        let name = field(def, "name")?;
        let prefix = format!(
            r#"extern typeof({name}) {name}; static void * __attribute__((__used__)) __attribute__((__section__(".discard.addressable"))) __UNIQUE_ID_addressable_{name}_"#
        );
        let Some(rest) = line.strip_prefix(&prefix) else {
            continue;
        };
        let Some((id, body)) = rest.split_once(" = ") else {
            continue;
        };
        if id.is_empty() || !id.bytes().all(|b| b.is_ascii_digit()) {
            continue;
        }
        for license in ["GPL", ""] {
            let expected = format!(
                r#"(void *)(uintptr_t)&{name}; asm(".section \".export_symbol\",\"a\" ; __export_symbol_{name}: ; .asciz \"{license}\" ; .ascii \"\" \"\\0\" ; .balign 8 ; .quad {name} ; .previous");"#
            );
            if body == expected {
                let kind = if license == "GPL" {
                    "EXPORT_SYMBOL_GPL"
                } else {
                    "EXPORT_SYMBOL"
                };
                return Ok((name.to_owned(), kind.to_owned()));
            }
        }
    }
    bail!(
        "unhandled top-level data or assembly: {} at byte {offset}",
        n["kind"]
    )
}

fn unit(file: &str, text: &mut String, mode: &str, stage: &Path, index: usize) -> Result<Unit> {
    let path = Path::new(file).canonicalize()?;
    let is_preprocessed = path.extension().is_some_and(|s| s == "i");
    ensure!(
        is_preprocessed || path.extension().is_some_and(|s| s == "c"),
        "expected .c or .i"
    );
    ensure!(
        path.is_file() && path.metadata()?.len() <= 16 * 1024 * 1024,
        "need regular input <=16 MiB"
    );
    let src = fs::read_to_string(&path)?;
    for line in src.lines() {
        if let Some(directive) = line.trim_start().strip_prefix('#') {
            ensure!(
                is_preprocessed
                    && directive
                        .trim_start()
                        .starts_with(|c: char| c.is_ascii_digit()),
                "preprocess this unit with the actual build configuration first (make path/to/file.i)"
            );
        }
    }
    let root = ast(&path)?;
    ensure!(
        fs::read(&path)? == src.as_bytes(),
        "input changed during parse"
    );
    ensure!(root["kind"] == "TranslationUnitDecl", "no translation unit");
    let mut info = Unit {
        path: file.to_owned(),
        sha256: sha(src.as_bytes()),
        header_inline_bodies: BTreeSet::new(),
        header_register_declarations: BTreeSet::new(),
        functions: vec![],
        linux_exports: BTreeMap::new(),
        primary_definitions: BTreeSet::new(),
        native_substitutions: BTreeMap::new(),
        translation: None,
    };
    let mut definitions = vec![];
    let mut declarations = BTreeMap::new();
    let mut metadata = vec![];
    let mut aliases = BTreeMap::new();
    let mut fls = None;
    for n in children(&root) {
        if n["isImplicit"] == true {
            continue;
        }
        let header = !n["loc"]["includedFrom"].is_null();
        if n["kind"] == "FunctionDecl" {
            declarations.insert(field(n, "id")?.to_owned(), n);
        }
        match field(n, "kind")? {
            "TypedefDecl" => {
                let t = &n["type"];
                aliases.insert(
                    field(n, "name")?.to_owned(),
                    t["desugaredQualType"]
                        .as_str()
                        .unwrap_or(field(t, "qualType")?)
                        .to_owned(),
                );
            }
            "FunctionDecl" if children(n).iter().any(|p| p["kind"] == "CompoundStmt") => {
                if header {
                    ensure!(
                        mode == "draft" || (n["storageClass"] == "static" && n["inline"] == true),
                        "non-inline definition in included file: {}",
                        n["name"]
                    );
                    info.header_inline_bodies
                        .insert(field(n, "name")?.to_owned());
                    if n["name"] == "__fls" && sha(source_range(&src, n)?.as_bytes()) == X86_FLS {
                        fls = Some(field(n, "id")?);
                    }
                } else {
                    info.primary_definitions
                        .insert(field(n, "name")?.to_owned());
                    definitions.push(n);
                }
            }
            "FunctionDecl" | "RecordDecl" | "EnumDecl" | "StaticAssertDecl" | "EmptyDecl" => {}
            "VarDecl" if n["storageClass"] == "extern" && n["init"].is_null() => {}
            "VarDecl" if header && n["storageClass"] == "register" && n["init"].is_null() => {
                // A register declaration allocates no storage. A reference to
                // it in any selected body still fails Body::local.
                info.header_register_declarations
                    .insert(field(n, "name")?.to_owned());
            }
            "VarDecl" | "FileScopeAsmDecl" if !header && is_preprocessed => {
                if mode != "draft" || export(&src, n, &definitions).is_ok() {
                    metadata.push(n);
                }
            }
            _ if mode == "draft" => {}
            kind => bail!("unhandled top-level {kind}: {}", n["name"]),
        }
    }
    ensure!(!definitions.is_empty(), "no primary function bodies");
    let mut body = src.as_bytes().to_vec();
    for item in &metadata {
        let (name, kind) = export(&src, item, &definitions)?;
        info.linux_exports.insert(name, kind);
        // Clang's file-scope assembly isn't accepted by C2Rust. Transfer
        // only the exact checked EXPORT_SYMBOL expansion to the manifest.
        let off = item["loc"]["offset"].as_u64().context("missing offset")? as usize;
        let start = src[..off].rfind('\n').map_or(0, |n| n + 1);
        let end = src[off..].find('\n').map_or(src.len(), |n| off + n);
        body[start..end].fill(b' ');
    }
    ensure!(
        metadata.len() == 2 * info.linux_exports.len(),
        "incomplete or duplicate export metadata"
    );
    let raw = if mode != "lower" {
        let (draft, audit) = c2rust::translate(stage, index, &body, !is_preprocessed)?;
        ensure!(
            info.primary_definitions.is_subset(&audit.functions),
            "C2Rust omitted primary functions: {:?}",
            info.primary_definitions.difference(&audit.functions)
        );
        info.translation = Some(audit);
        Some(draft)
    } else {
        None
    };
    if mode == "draft" {
        return Ok(info);
    }
    for def in &definitions {
        let (function, code) = lower::function(def, &aliases, &declarations, fls)
            .with_context(|| format!("function {}", def["name"]))?;
        for call in &function.calls {
            ensure!(
                !info.header_inline_bodies.contains(call),
                "unconverted header call: {call}"
            );
        }
        info.functions.push(function);
        if mode == "lower" {
            text.push_str(&code);
        }
    }
    if let Some(draft) = raw {
        let (code, rules) = c2rust::reconstruct(draft, &info, &definitions, &src)?;
        text.push_str(&code);
        info.native_substitutions = rules;
    }
    Ok(info)
}

// Audited Linux lib/math/int_sqrt.c (Davidlohr Bueso, GPL-2.0). Its contract
// is floor(sqrt(x)) on u64, exactly u64::isqrt. A changed body, a different
// __fls implementation, or another ABI invalidates this rule. Never match by
// name alone. The ordinary typed reconstruction is still checked first.
pub fn native_rule(
    f: &Function,
    def: &Node,
    src: &str,
) -> Result<Option<(&'static str, syn::ItemFn)>> {
    if f.name == "int_sqrt"
        && f.result == "u64"
        && f.parameters == ["u64"]
        && f.intrinsics.len() == 1
        && f.calls.is_empty()
        && !f.internal
        && sha(source_range(src, def)?.as_bytes())
            == "22d335114e54dc7a59ce481c25650aa2f161f076a33c1a22d220e3cbe094139a"
    {
        return Ok(Some((
            "core::num u64::isqrt; exact Linux 7.3.8 LP64 floor-root contract, replaces __fls and digit loop",
            syn::parse_quote!(
                pub fn int_sqrt(x: u64) -> u64 {
                    x.isqrt()
                }
            ),
        )));
    }
    // arch/x86/lib/misc.c: Linux's -fno-strict-overflow makes -INT_MIN
    // wrap to INT_MIN. The original therefore returns 2, not 11, there.
    if f.name == "num_digits"
        && !f.internal
        && f.result == "i32"
        && f.parameters == ["i32"]
        && f.calls.is_empty()
        && f.intrinsics.is_empty()
        && sha(source_range(src, def)?.as_bytes())
            == "11014caf4a9559a3fa3d854aeddff4baf22d0563d2e0a7a4d8b8144f2cf8faf6"
    {
        return Ok(Some((
            "Linux 7.3.8 x86 num_digits: ilog10, including wrapping INT_MIN result 2",
            syn::parse_quote!(
                pub fn num_digits(val: i32) -> i32 {
                    let magnitude = val.wrapping_abs().max(1) as u32;
                    1 + i32::from(val < 0) + magnitude.ilog10() as i32
                }
            ),
        )));
    }
    Ok(None)
}

fn closure(units: &[Unit]) -> Result<BTreeSet<&str>> {
    let mut graph = BTreeMap::new();
    let mut exports = BTreeSet::new();
    for (i, unit) in units.iter().enumerate() {
        for f in &unit.functions {
            ensure!(
                graph.insert(f.name.as_str(), (i, f)).is_none(),
                "colliding definition: {}",
                f.name
            );
            if !f.internal {
                exports.insert(f.name.as_str());
            }
        }
    }
    ensure!(!exports.is_empty(), "no externally callable entry point");
    // A topological pass rules out cycles (unbounded kernel stack usage).
    let mut done = BTreeSet::new();
    while done.len() < graph.len() {
        let count = done.len();
        for (&name, &(owner, f)) in &graph {
            for call in &f.calls {
                let (target, callee) = graph
                    .get(call.as_str())
                    .with_context(|| format!("{name} calls unconverted {call}"))?;
                ensure!(
                    !callee.internal || *target == owner,
                    "cross-unit call to static {call}"
                );
                let abi = f
                    .call_abis
                    .get(call)
                    .context("missing call-site prototype")?;
                ensure!(
                    abi.result == callee.result && abi.parameters == callee.parameters,
                    "cross-unit ABI mismatch: {name} calls {call}"
                );
            }
            if f.calls.iter().all(|call| done.contains(call.as_str())) {
                done.insert(name);
            }
        }
        ensure!(done.len() > count, "recursive call graph");
    }
    Ok(exports)
}

pub fn check_object(object: &Path, expected: &BTreeSet<&str>) -> Result<()> {
    let sections = command(Command::new("readelf").arg("-SW").arg(object))?;
    ensure!(
        !sections.contains(".eh_frame"),
        "unexpected runtime unwinding metadata"
    );
    let undefined = command(Command::new("nm").arg("-u").arg(object))?;
    ensure!(
        undefined.is_empty(),
        "unexpected runtime dependency: {undefined}"
    );
    let names = command(
        Command::new("nm")
            .args(["--defined-only", "-g", "-P"])
            .arg(object),
    )?;
    let mut symbols = BTreeSet::new();
    for line in names.lines() {
        let mut fields = line.split_whitespace();
        let name = fields.next().context("empty symbol")?;
        ensure!(
            fields.next() == Some("T"),
            "unexpected data or weak symbol: {line}"
        );
        symbols.insert(name);
    }
    ensure!(
        &symbols == expected,
        "ABI symbol mismatch: {symbols:?} vs {expected:?}"
    );
    let disasm = command(
        Command::new("objdump")
            .args(["-d", "--no-show-raw-insn"])
            .arg(object),
    )?;
    for line in disasm.lines().filter(|l| l.contains(":\t")) {
        ensure!(
            !["%xmm", "%ymm", "%zmm", "%mm", "%st(", "%k0", "%k1"]
                .iter()
                .any(|s| line.contains(s)),
            "unexpected vector or floating-point register: {line}"
        );
    }
    Ok(())
}

fn clang() -> String {
    env::var("CLANG").unwrap_or_else(|_| {
        if Path::new("/opt/rocm/llvm/bin/clang").is_file() {
            "/opt/rocm/llvm/bin/clang".into()
        } else {
            "clang".into()
        }
    })
}

pub fn run(mode: &str, out: &Path, inputs: &[String]) -> Result<()> {
    ensure!(
        !out.try_exists()?,
        "output already exists: {}",
        out.display()
    );
    let stage = tempfile::tempdir_in(parent(out))?;
    let mut text = String::from(
        "// Generated research candidate. See candidate.json for input identities.\n#![no_std]\n",
    );
    if mode == "convert" {
        text.push_str("#[forbid(unsafe_code)]\nmod implementation {\n");
    }
    let units = inputs
        .iter()
        .enumerate()
        .map(|(i, file)| unit(file, &mut text, mode, stage.path(), i).with_context(|| file.clone()))
        .collect::<Result<Vec<_>>>()?;
    if mode == "draft" {
        let report = serde_json::json!({"schema":1,"status":"quarantined","promotable":false,"units":units,
            "scope":"C2Rust drafts only; definitions checked by name, not behavior, ABI or data coverage"});
        fs::write(
            stage.path().join("draft.json"),
            serde_json::to_vec_pretty(&report)?,
        )?;
        renameat_with(CWD, stage.path(), CWD, out, RenameFlags::NOREPLACE)?;
        println!("{} draft(s) quarantined: {}", units.len(), out.display());
        return Ok(());
    }
    let exports = closure(&units)?;
    if mode == "convert" {
        text.push_str("}\n");
        for (index, f) in units
            .iter()
            .flat_map(|u| &u.functions)
            .filter(|f| !f.internal)
            .enumerate()
        {
            text.push_str(&c2rust::bridge(f, index));
        }
    }
    let source = stage.path().join("candidate.rs");
    let object = stage.path().join("candidate.o");
    fs::write(&source, text)?;
    command(
        Command::new("rustfmt")
            .args(["--edition", "2024"])
            .arg(&source),
    )?;
    command(
        Command::new("rustc")
            .args(RUST_FLAGS)
            .arg(&source)
            .arg("-o")
            .arg(&object),
    )?;
    check_object(&object, &exports)?;
    let manifest = serde_json::json!({
        "schema":1, "status":"research-only", "promotable":false,"backend":mode,
        "scope":"primary bodies in supplied x86-64 LP64 units; defined C inputs only; excludes inactive code and uncalled inline headers",
        "units":units, "abi_symbols":exports, "unresolved_symbols":[],
        "clang":command(Command::new(clang()).arg("--version"))?.lines().next(),
        "rustc":command(Command::new("rustc").arg("--version"))?.trim(), "rust_flags":RUST_FLAGS,
        "rust_sha256":sha(&fs::read(&source)?), "object_sha256":sha(&fs::read(&object)?),
        "open":["behavior","per-function performance","ABI and call-site integration","boot","safety review","owner approval"]
    });
    fs::write(
        stage.path().join("candidate.json"),
        serde_json::to_vec_pretty(&manifest)?,
    )?;
    renameat_with(CWD, stage.path(), CWD, out, RenameFlags::NOREPLACE)?;
    println!(
        "{} configured unit(s), {} ABI symbols; research candidate: {}",
        units.len(),
        exports.len(),
        out.display()
    );
    Ok(())
}
