// SPDX-License-Identifier: GPL-2.0-only
//! Kbuild .cmd files are evidence of compilation, not instructions to replay.
//! Include even the records we can't resolve. An undefined ELF symbol is a
//! dependency hint, not proof of a call or of a final link.
use crate::{parent, sha};
use anyhow::{Context, Result, ensure};
use serde::Serialize;
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::Path,
    process::Command,
};
use tempfile::NamedTempFile;

#[derive(Default, Serialize)]
struct Object {
    source: Option<String>,
    source_sha256: Option<String>,
    command_sha256: String,
    object_sha256: Option<String>,
    text: Vec<String>,
    global_text: BTreeSet<String>,
    external: BTreeSet<String>,
    writable: BTreeSet<String>,
    depends_on: BTreeSet<String>,
    unresolved: BTreeSet<String>,
    status: &'static str,
}

fn collect(
    root: &Path,
    build: &Path,
    dir: &Path,
    records: &mut BTreeMap<String, Object>,
) -> Result<()> {
    for entry in fs::read_dir(dir)? {
        let entry = entry?;
        let path = entry.path();
        let kind = entry.file_type()?;
        if kind.is_dir() {
            collect(root, build, &path, records)?;
            continue;
        }
        let filename = entry.file_name();
        let Some(name) = filename
            .to_str()
            .and_then(|s| s.strip_prefix('.'))
            .and_then(|s| s.strip_suffix(".cmd"))
            .filter(|s| s.ends_with(".o"))
        else {
            continue;
        };
        ensure!(kind.is_file(), "invalid command record {}", path.display());
        let object = dir.join(name);
        let relative = object
            .strip_prefix(build)?
            .to_str()
            .context("non-UTF8 object path")?;
        let input = fs::read_to_string(&path)?;
        let mut rec = Object {
            command_sha256: sha(input.as_bytes()),
            status: "no-source-record",
            ..Default::default()
        };
        if let Some(line) = input.lines().find(|l| l.starts_with("source_")) {
            let (key, value) = line
                .split_once(":=")
                .context("unsupported .cmd source syntax")?;
            if key
                .trim()
                .strip_prefix("source_")
                .is_some_and(|k| build.join(k) == object)
            {
                let src = build.join(value.trim());
                if src.starts_with(build) && !src.starts_with(root) {
                    rec.status = "generated-or-relative";
                } else if let Ok(source) = src.canonicalize()
                    && source.starts_with(root)
                    && source.is_file()
                {
                    let rel = source
                        .strip_prefix(root)?
                        .to_str()
                        .context("non-UTF8 source path")?;
                    rec.source = Some(rel.to_owned());
                    rec.source_sha256 = Some(sha(&fs::read(&source)?));
                    rec.status = if rel.starts_with("tools/") || rel.starts_with("scripts/") {
                        "tooling"
                    } else if rel.ends_with(".c") {
                        "C-pending"
                    } else {
                        "non-C"
                    };
                } else {
                    rec.status = "unresolved-source";
                }
            } else {
                rec.status = "different-output-path";
            }
        }
        if object.symlink_metadata().is_ok_and(|m| m.is_file()) {
            rec.object_sha256 = Some(sha(&fs::read(&object)?));
        } else {
            rec.status = "missing-object";
        }
        ensure!(
            records.insert(relative.into(), rec).is_none(),
            "duplicate Kbuild object"
        );
    }
    Ok(())
}

pub fn index(root: &Path, build: &Path, dest: &Path) -> Result<()> {
    let root = root.canonicalize()?;
    let build = build.canonicalize()?;
    ensure!(!dest.try_exists()?, "refusing to replace queue");
    let config = sha(&fs::read(build.join(".config"))?);
    let mut records = BTreeMap::new();
    collect(&root, &build, &build, &mut records)?;
    ensure!(!records.is_empty(), "no .o.cmd records found");
    let mut providers: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    let query: Vec<_> = records
        .iter()
        .filter(|(_, v)| v.source.is_some() && v.object_sha256.is_some())
        .map(|(p, _)| format!("./{p}"))
        .collect();
    for batch in query.chunks(64) {
        let output = Command::new("nm")
            .current_dir(&build)
            .args(["-A", "-P", "--"])
            .args(batch)
            .output()?;
        if !output.stderr.is_empty() {
            eprint!("{}", String::from_utf8_lossy(&output.stderr));
        }
        ensure!(output.status.success(), "nm failed on object batch");
        for line in std::str::from_utf8(&output.stdout)?.lines() {
            let (path, fields) = line.split_once(": ").context("unexpected nm record")?;
            let path = path.strip_prefix("./").unwrap_or(path);
            let obj = records
                .get_mut(path)
                .context("symbol from unknown object")?;
            let mut parts = fields.split_whitespace();
            let name = parts.next().context("missing symbol")?;
            let kind = parts.next().context("missing symbol kind")?;
            if matches!(kind, "U" | "w" | "v") {
                obj.external.insert(name.into());
                continue;
            }
            if matches!(kind, "T" | "W" | "t") {
                obj.text.push(name.into());
                if kind != "t" {
                    obj.global_text.insert(name.into());
                }
            }
            if matches!(
                kind,
                "b" | "B" | "d" | "D" | "C" | "G" | "g" | "S" | "s" | "V"
            ) && !name.starts_with("__UNIQUE_ID_addressable_")
            {
                obj.writable.insert(name.into());
            }
            if kind.bytes().next().is_some_and(|c| c.is_ascii_uppercase())
                && obj.status != "tooling"
            {
                providers
                    .entry(name.into())
                    .or_default()
                    .insert(path.into());
            }
        }
    }
    let mut leaves = vec![];
    let mut counts = BTreeMap::new();
    let mut c_text = 0;
    for obj in records.values_mut() {
        for symbol in &obj.external {
            if let Some(targets) = providers.get(symbol) {
                obj.depends_on.extend(targets.iter().cloned());
            } else {
                obj.unresolved.insert(symbol.clone());
            }
        }
    }
    for (path, obj) in &records {
        if obj.status == "C-pending" {
            c_text += obj.text.len();
            if obj.external.is_empty() && obj.writable.is_empty() && !obj.global_text.is_empty() {
                leaves.push(path.as_str());
            }
        }
        *counts.entry(obj.status).or_insert(0usize) += 1;
    }
    leaves.sort_by_key(|p| (!p.starts_with("lib/"), records[*p].text.len(), *p));
    let summary = serde_json::json!({"config_sha256":config,"object_records":records.len(),
        "counts":counts,"c_text_symbols":c_text,"candidate_leaves":leaves.len()});
    let mut tmp = NamedTempFile::new_in(parent(dest))?;
    serde_json::to_writer(
        &mut tmp,
        &serde_json::json!({
            "schema":1,"summary":summary,"leaf_order":leaves,"objects":records,
            "scope":"observed Kbuild records; includes stale or unlinked objects. ELF hints omit inlined and indirect calls. No approval or conversion inferred."
        }),
    )?;
    tmp.persist_noclobber(dest)?;
    println!("{}", serde_json::to_string_pretty(&summary)?);
    Ok(())
}
