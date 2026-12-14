// SPDX-License-Identifier: GPL-2.0-only
use crate::{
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
const RUST_FLAGS: &[&str] = &[
    "--edition=2024",
    "--target=x86_64-unknown-linux-gnu",
    "--crate-type=lib",
    "--emit=obj",
    "-Cpanic=abort",
    "-Copt-level=3",
    "-Cno-redzone=yes",
    "-Crelocation-model=static",
    "-Ccode-model=kernel",
    "-Cno-vectorize-loops",
    "-Cno-vectorize-slp",
    "-Ccodegen-units=1",
    "-Dwarnings",
];

#[derive(Serialize)]
struct Unit {
    path: String,
    sha256: String,
    header_inline_bodies: BTreeSet<String>,
    header_register_declarations: BTreeSet<String>,
    functions: Vec<Function>,
    linux_exports: BTreeMap<String, String>,
}

fn command(cmd: &mut Command) -> Result<String> {
    let out = cmd
        .stderr(Stdio::inherit())
        .output()
        .with_context(|| format!("start {cmd:?}"))?;
    ensure!(out.status.success(), "{cmd:?}: {}", out.status);
    Ok(String::from_utf8(out.stdout)?)
}

fn ast(clang: &str, path: &Path) -> Result<Node> {
    const MAX: u64 = 96 * 1024 * 1024;
    let mut child = Command::new(clang)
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
        .spawn()?;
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

fn source_range<'a>(src: &'a str, n: &Node) -> Result<&'a str> {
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
fn export(src: &str, n: &Node, definitions: &[&Node]) -> Result<(String, String)> {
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

fn unit(clang: &str, file: &str, text: &mut String) -> Result<Unit> {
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
    let root = ast(clang, &path)?;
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
    };
    let mut definitions = vec![];
    let mut metadata = vec![];
    let mut aliases = BTreeMap::new();
    let mut fls = None;
    for n in children(&root) {
        if n["isImplicit"] == true {
            continue;
        }
        let header = !n["loc"]["includedFrom"].is_null();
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
                        n["storageClass"] == "static" && n["inline"] == true,
                        "non-inline definition in included file: {}",
                        n["name"]
                    );
                    info.header_inline_bodies
                        .insert(field(n, "name")?.to_owned());
                    if n["name"] == "__fls" && sha(source_range(&src, n)?.as_bytes()) == X86_FLS {
                        fls = Some(field(n, "id")?);
                    }
                } else {
                    definitions.push(n);
                }
            }
            "FunctionDecl" | "RecordDecl" | "EnumDecl" | "StaticAssertDecl" | "EmptyDecl" => {}
            "VarDecl" if n["storageClass"] == "extern" && n["init"].is_null() => {}
            "VarDecl" if header && n["storageClass"] == "register" && n["init"].is_null() => {
                // A register declaration allocates no storage. A reference to
                // it in any selected body still fails Body::local.
                info.header_register_declarations.insert(field(n,"name")?.to_owned());
            }
            "VarDecl" | "FileScopeAsmDecl" if !header && is_preprocessed => metadata.push(n),
            kind => bail!("unhandled top-level {kind}: {}", n["name"]),
        }
    }
    ensure!(!definitions.is_empty(), "no primary function bodies");
    for item in &metadata {
        let (name, kind) = export(&src, item, &definitions)?;
        info.linux_exports.insert(name, kind);
    }
    ensure!(
        metadata.len() == 2 * info.linux_exports.len(),
        "incomplete or duplicate export metadata"
    );
    for def in definitions {
        let (function, code) = lower::function(def, &aliases, fls)
            .with_context(|| format!("function {}", def["name"]))?;
        for call in &function.calls {
            ensure!(
                !info.header_inline_bodies.contains(call),
                "unconverted header call: {call}"
            );
        }
        info.functions.push(function);
        text.push_str(&code);
    }
    Ok(info)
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
            }
            if f.calls.iter().all(|call| done.contains(call.as_str())) {
                done.insert(name);
            }
        }
        ensure!(done.len() > count, "recursive call graph");
    }
    Ok(exports)
}

fn check_object(object: &Path, expected: &BTreeSet<&str>) -> Result<()> {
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

pub fn run(out: &Path, inputs: &[String]) -> Result<()> {
    ensure!(
        !out.try_exists()?,
        "output already exists: {}",
        out.display()
    );
    let stage = tempfile::tempdir_in(parent(out))?;
    let clang = env::var("CLANG").unwrap_or_else(|_| {
        if Path::new("/opt/rocm/llvm/bin/clang").is_file() {
            "/opt/rocm/llvm/bin/clang".into()
        } else {
            "clang".into()
        }
    });
    let mut text = String::from(
        "// Generated research candidate. See candidate.json for input identities.\n#![no_std]\n",
    );
    let units = inputs
        .iter()
        .map(|file| unit(&clang, file, &mut text).with_context(|| file.clone()))
        .collect::<Result<Vec<_>>>()?;
    let exports = closure(&units)?;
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
        "schema":1, "status":"research-only", "promotable":false,
        "scope":"primary bodies in supplied x86-64 LP64 units; defined C inputs only; excludes inactive code and uncalled inline headers",
        "units":units, "abi_symbols":exports, "unresolved_symbols":[],
        "clang":command(Command::new(&clang).arg("--version"))?.lines().next(),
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
