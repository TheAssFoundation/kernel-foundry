// SPDX-License-Identifier: GPL-2.0-only
//! Project a closed table recurrence out of a complete Kbuild translation
//! unit. Preserve an inventory of *all* declarations, including unused header
//! bodies. Only the two typed primary definitions are passed to C2Rust.
use super::{Fold, elf, inspect};
use crate::{
    convert::{export, source_range},
    lower::{children, field},
    sha, stream,
};
use anyhow::{Context, Result, bail, ensure};
use serde_json::{Value as Node, json};
use std::{collections::BTreeMap, fs, path::Path};

fn header_kind(n: &Node) -> Result<&'static str> {
    let has = |kind: &str| children(n).iter().any(|x| x["kind"] == kind);
    Ok(match field(n, "kind")? {
        "FunctionDecl" if has("CompoundStmt") => {
            ensure!(
                n["inline"] == true
                    && (n["storageClass"] == "static"
                        || (n["storageClass"] == "extern" && has("GNUInlineAttr")))
                    && !has("UsedAttr")
                    && !has("ConstructorAttr")
                    && !has("DestructorAttr"),
                "unsupported header definition: {}",
                n["name"]
            );
            "outside-fold-inline"
        }
        "FunctionDecl" => "prototype",
        "TypedefDecl" | "RecordDecl" | "EnumDecl" => "type",
        "StaticAssertDecl" | "EmptyDecl" => "compile-time",
        "VarDecl" if n["init"].is_null() && n["storageClass"] == "extern" => "external",
        "VarDecl" if n["init"].is_null() && n["storageClass"] == "register" => "register",
        "VarDecl"
            if n["storageClass"] == "static"
                && n["type"]["qualType"] == "const bool"
                && n["init"] == "c"
                && has("UnusedAttr")
                && !has("UsedAttr")
                && !has("SectionAttr") =>
        {
            "outside-fold-constant"
        }
        _ => bail!("unsupported header {} {}", n["kind"], n["name"]),
    })
}

fn module_info(src: &str, check: &Node, var: &Node, key: &str, module: &str) -> Result<String> {
    let name = field(var, "name")?;
    let id = name
        .strip_prefix("__UNIQUE_ID_modinfo_")
        .context("unexpected module variable")?;
    let [value, used, section, align] = children(var) else {
        bail!("module attributes changed")
    };
    ensure!(
        check["kind"] == "StaticAssertDecl"
            && var["kind"] == "VarDecl"
            && !id.is_empty()
            && id.bytes().all(|b| b.is_ascii_digit())
            && value["kind"] == "StringLiteral"
            && used["kind"] == "UsedAttr"
            && section["kind"] == "SectionAttr"
            && section["section_name"] == ".modinfo"
            && align["kind"] == "AlignedAttr",
        "invalid module information"
    );
    let record = field(value, "value")?
        .strip_prefix('"')
        .and_then(|v| v.strip_suffix('"'))
        .context("non-string module data")?;
    let text = record
        .strip_prefix(&format!("{module}.{key}="))
        .context("wrong module tag")?;
    ensure!(
        !text.is_empty()
            && text
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b" ./-_".contains(&b)),
        "unsupported module text"
    );
    let assertion = format!(
        r#"_Static_assert(sizeof("{text}") - 1 == __builtin_strlen("{text}"), "MODULE_INFO(" "{key}" ", ...) contains embedded NUL byte")"#
    );
    let definition = format!(
        r#"static const char {name}[] __attribute__((__used__)) __attribute__((__section__(".modinfo"))) __attribute__((__aligned__(1))) = "{module}" "." "{key}" "=" "{text}""#
    );
    ensure!(
        source_range(src, check)? == assertion && source_range(src, var)? == definition,
        "unreviewed MODULE_INFO expansion for {key}"
    );
    Ok(record.to_owned())
}

pub(super) fn project(input: &Path, src: &str, dir: &Path) -> Result<(String, Fold, Node)> {
    let object = input.with_extension("o");
    ensure!(
        object.is_file() && object.metadata()?.len() <= 1024 * 1024,
        "expected a small adjacent Kbuild .o"
    );
    let bytes = fs::read(object)?;
    let module = input
        .file_stem()
        .and_then(|s| s.to_str())
        .context("missing module name")?;
    for line in src.lines() {
        if let Some(d) = line.trim_start().strip_prefix('#') {
            ensure!(
                d.trim_start().starts_with(|c: char| c.is_ascii_digit()),
                "expected preprocessed input"
            );
        }
    }
    let mut primary = vec![];
    let mut aliases = vec![];
    let mut counts = BTreeMap::new();
    let mut ledger = Vec::new();
    let ast_bytes = stream::walk(&input.canonicalize()?, |n| {
        let role = if n["isImplicit"] == true {
            ensure!(
                matches!(field(&n, "kind")?, "FunctionDecl" | "TypedefDecl"),
                "unknown implicit declaration"
            );
            "compiler-implicit"
        } else if !n["loc"]["includedFrom"].is_null() {
            header_kind(&n)?
        } else {
            "primary"
        };
        *counts.entry(role).or_insert(0usize) += 1;
        serde_json::to_writer(
            &mut ledger,
            &json!({
                "kind":n["kind"],"name":n["name"],"offset":n["loc"]["offset"],"role":role
            }),
        )?;
        ledger.push(b'\n');
        ensure!(
            ledger.len() <= 16 * 1024 * 1024,
            "oversized declaration inventory"
        );
        if role == "primary" {
            ensure!(
                primary.len() < 11,
                "extra primary declaration: {}",
                n["name"]
            );
            primary.push(n);
        } else if role == "type"
            && n["kind"] == "TypedefDecl"
            && matches!(n["name"].as_str(), Some("u8" | "u16" | "size_t"))
        {
            ensure!(aliases.len() < 3, "duplicate ABI typedef");
            aliases.push(n);
        }
        Ok(())
    })?;
    let [table, function, proto, address, asm, rest @ ..] = primary.as_slice() else {
        bail!("missing primary declarations")
    };
    ensure!(
        rest.len() == 6
            && proto["kind"] == "FunctionDecl"
            && proto["storageClass"] == "extern"
            && proto["previousDecl"] == function["id"]
            && proto["name"] == function["name"]
            && address["kind"] == "VarDecl"
            && asm["kind"] == "FileScopeAsmDecl",
        "expected one table, function, export and three module tags"
    );
    let (symbol, class) = export(src, address, &[function])?;
    for declaration in [proto, asm] {
        ensure!(
            export(src, declaration, &[function])? == (symbol.clone(), class.clone()),
            "export mismatch"
        );
    }
    let mut tags = BTreeMap::new();
    for (pair, key) in rest.chunks_exact(2).zip(["description", "file", "license"]) {
        let record = module_info(src, &pair[0], &pair[1], key, module)?;
        ensure!(
            tags.insert(field(&pair[1], "name")?, record).is_none(),
            "duplicate module variable"
        );
    }
    let core = format!(
        "typedef unsigned char u8; typedef unsigned short u16; typedef unsigned long size_t;\n{};\n{}\n",
        source_range(src, table)?,
        source_range(src, function)?
    );
    ensure!(core.len() <= 65536, "oversized byte fold");
    let address_name = field(address, "name")?.to_owned();
    aliases.extend([table.clone(), function.clone()]);
    let fold = inspect(&aliases)?;
    elf::check(&bytes, &fold, &class, &address_name, &tags)?;
    fs::write(dir.join("declarations.jsonl"), &ledger)?;
    let report = json!({
        "ast_bytes":ast_bytes,"declarations":counts,"declarations_sha256":sha(&ledger),
        "symbol":symbol,"export":class,"modinfo":tags,"object_sha256":sha(&bytes),
        "table":fold.table.to_string(),"table_entries":fold.values.len(),
        "scope":"full configured C input; checked ELF data, symbols and metadata; no transfer to kernel"
    });
    Ok((core, fold, report))
}
