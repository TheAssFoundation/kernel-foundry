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
    path::{Path, PathBuf},
    process::Command,
};
use tempfile::NamedTempFile;

#[derive(Default, Serialize)]
struct Object {
    source: Option<String>,
    source_sha256: Option<String>,
    command_sha256: String,
    object_sha256: Option<String>,
    preprocessed_sha256: Option<String>,
    preprocess_command_sha256: Option<String>,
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
                if let Ok(source) = src.canonicalize()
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
                } else if src.starts_with(build) {
                    rec.status = "generated-or-relative";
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
        let pre = object.with_extension("i");
        let cmd = path.with_extension("").with_extension("i.cmd");
        if rec.status == "C-pending"
            && pre.symlink_metadata().is_ok_and(|m| m.is_file())
            && cmd.symlink_metadata().is_ok_and(|m| m.is_file())
        {
            rec.preprocessed_sha256 = Some(sha(&fs::read(pre)?));
            rec.preprocess_command_sha256 = Some(sha(&fs::read(cmd)?));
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
            "source_root":root,"build_root":build,
            "scope":"observed Kbuild records; includes stale or unlinked objects. ELF hints omit inlined and indirect calls. No approval or conversion inferred."
        }),
    )?;
    tmp.persist_noclobber(dest)?;
    println!("{}", serde_json::to_string_pretty(&summary)?);
    Ok(())
}

/// A configured benchmark must use exactly the objects indexed by `queue`.
/// Read saved commands as data only. Unsupported Kbuild spellings fail closed.
pub struct Snapshot {
    data: serde_json::Value,
    digest: String,
    root: PathBuf,
    build: PathBuf,
}

impl Snapshot {
    pub fn objects(&self) -> Result<&serde_json::Map<String, serde_json::Value>> {
        self.data["objects"]
            .as_object()
            .context("missing queue records")
    }

    pub fn input(&self, key: &str) -> Result<PathBuf> {
        let rel = Path::new(key);
        ensure!(
            rel.extension().is_some_and(|e| e == "o")
                && rel
                    .components()
                    .all(|c| matches!(c, std::path::Component::Normal(_))),
            "invalid queue key"
        );
        let path = self.build.join(rel.with_extension("i"));
        ensure!(
            path.canonicalize()? == path,
            "unresolved or aliased .i input"
        );
        Ok(path)
    }

    pub fn load(path: &Path) -> Result<Self> {
        let bytes = fs::read(path)?;
        let data: serde_json::Value = serde_json::from_slice(&bytes)?;
        ensure!(data["schema"] == 1, "unknown queue schema");
        let root = Path::new(
            data["source_root"]
                .as_str()
                .context("missing source root")?,
        )
        .canonicalize()?;
        let build =
            Path::new(data["build_root"].as_str().context("missing build root")?).canonicalize()?;
        let config = fs::read_to_string(build.join(".config"))?;
        ensure!(
            data["summary"]["config_sha256"] == sha(config.as_bytes()),
            "configuration changed since queue"
        );
        ensure!(
            config.lines().any(|s| s == "CONFIG_X86_64=y"),
            "only x86-64 Kbuild is supported"
        );
        Ok(Self {
            data,
            digest: sha(&bytes),
            root,
            build,
        })
    }

    pub fn identity(&self) -> serde_json::Value {
        serde_json::json!({"queue_sha256":self.digest, "config_sha256":self.data["summary"]["config_sha256"]})
    }

    pub fn reference(
        &self,
        unit: &Path,
        expected_sha: &str,
        names: &BTreeSet<&str>,
    ) -> Result<Vec<u8>> {
        let input = unit.canonicalize()?;
        let rel = input
            .strip_prefix(&self.build)
            .context("input outside Kbuild output")?;
        ensure!(
            rel.extension().is_some_and(|e| e == "i"),
            "Kbuild verification requires .i inputs"
        );
        let object = rel.with_extension("o");
        let key = object.to_str().context("non-UTF8 Kbuild path")?;
        let rec = &self.data["objects"][key];
        ensure!(
            rec["status"] == "C-pending" && rec["preprocessed_sha256"] == expected_sha,
            "unindexed or changed preprocessed input: {key}"
        );
        ensure!(
            rec["global_text"] == serde_json::to_value(names)?
                && rec["writable"] == serde_json::json!([]),
            "configured public functions or data differ: {key}"
        );
        let src = self
            .root
            .join(rec["source"].as_str().context("missing source")?)
            .canonicalize()?;
        ensure!(
            src.starts_with(&self.root) && rec["source_sha256"] == sha(&fs::read(&src)?),
            "upstream source changed: {key}"
        );
        let mut flags = None;
        for (output, field) in [
            (rel, "preprocess_command_sha256"),
            (&object, "command_sha256"),
        ] {
            let cmd = output.with_file_name(format!(
                ".{}.cmd",
                output.file_name().unwrap().to_string_lossy()
            ));
            let text = fs::read_to_string(self.build.join(cmd))?;
            ensure!(
                rec[field] == sha(text.as_bytes()),
                "Kbuild command changed: {key}"
            );
            let label = output.to_str().context("non-UTF8 output")?;
            let source = text
                .lines()
                .find_map(|l| l.strip_prefix(&format!("source_{label} :=")))
                .context("missing Kbuild source")?;
            ensure!(
                self.build.join(source.trim()).canonicalize()? == src,
                "mismatched .i/.o source"
            );
            let line = text
                .lines()
                .next()
                .and_then(|l| l.strip_prefix(&format!("savedcmd_{label} := ")))
                .context("unsupported Kbuild command")?;
            let words = line
                .split_whitespace()
                .take_while(|s| *s != ";")
                .collect::<Vec<_>>();
            ensure!(
                words.contains(&"-m64")
                    && words.contains(&"-fno-strict-overflow")
                    && words.contains(&if output == rel { "-E" } else { "-c" })
                    && words.windows(2).any(|w| w == ["-o", label]),
                "unsupported target or command: {key}"
            );
            let normalized = words
                .into_iter()
                .filter(|s| {
                    !matches!(*s, "-E" | "-c") && !s.starts_with("-Wp,-MMD,") && *s != label
                })
                .map(str::to_owned)
                .collect::<Vec<_>>();
            if let Some(prior) = &flags {
                ensure!(
                    prior == &normalized,
                    "different .i/.o compilation flags: {key}"
                );
            }
            flags = Some(normalized);
        }
        let bytes = fs::read(self.build.join(&object))?;
        ensure!(
            rec["object_sha256"] == sha(&bytes),
            "configured object changed: {key}"
        );
        Ok(bytes)
    }
}
