// SPDX-License-Identifier: GPL-2.0-only
//! Tree coverage is independent of a particular Kbuild configuration. The JSONL
//! footer binds every record (including links, unknown languages and configs).
use crate::{parent, sha};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet, VecDeque},
    fs,
    io::{BufRead, BufReader, BufWriter, Write},
    path::Path,
};
use tempfile::NamedTempFile;

#[derive(Serialize, Deserialize)]
struct File {
    path: String,
    subsystem: String,
    language: String,
    sha256: String,
    bytes: u64,
    executable: bool,
    status: String,
    includes: BTreeSet<String>,
    unsafe_lines: Vec<usize>,
    test_hint: bool,
}

#[derive(Default, Serialize, Deserialize)]
pub(crate) struct Summary {
    schema: u32,
    files: usize,
    bytes: u64,
    languages: BTreeMap<String, usize>,
    subsystems: BTreeMap<String, usize>,
    pub config_sha256: Option<String>,
    pub records_sha256: String,
}

fn language(path: &Path) -> &'static str {
    let name = path.file_name().unwrap_or_default().to_string_lossy();
    if name.starts_with("Kconfig") || name.starts_with("Kbuild") || name.starts_with("Makefile") {
        return "build";
    }
    match path.extension().and_then(|s| s.to_str()).unwrap_or("") {
        "c" => "C",
        "h" | "hpp" => "header",
        "cc" | "cpp" | "cxx" | "C" => "C++",
        "rs" => "Rust",
        "S" | "s" | "asm" => "assembly",
        "lds" | "ld" => "linker",
        "dts" | "dtsi" => "device-tree",
        "py" | "sh" | "pl" | "awk" => "script",
        _ => "other",
    }
}

fn walk(root: &Path, dir: &Path, emit: &mut impl FnMut(File) -> Result<()>) -> Result<()> {
    use std::os::unix::fs::PermissionsExt;
    let mut entries = fs::read_dir(dir)?.collect::<io::Result<Vec<_>>>()?;
    entries.sort_unstable_by_key(|e| e.file_name());
    for entry in entries {
        let path = entry.path();
        if dir == root && entry.file_name() == ".git" {
            continue;
        }
        let meta = fs::symlink_metadata(&path)?;
        if meta.is_dir() {
            walk(root, &path, emit)?;
            continue;
        }
        let rel = path
            .strip_prefix(root)?
            .to_str()
            .context("non-UTF-8 source path")?;
        let (lang, bytes) = if meta.is_symlink() {
            (
                "symlink",
                fs::read_link(&path)?
                    .as_os_str()
                    .as_encoded_bytes()
                    .to_vec(),
            )
        } else {
            ensure!(meta.is_file(), "non-regular entry {rel}");
            (
                language(&path),
                fs::read(&path).with_context(|| rel.to_owned())?,
            )
        };
        let mut includes = BTreeSet::new();
        let mut unsafe_lines = vec![];
        if matches!(lang, "C" | "C++" | "header" | "assembly" | "Rust") {
            for (i, line) in bytes.split(|&b| b == b'\n').enumerate() {
                if lang == "Rust" {
                    if line
                        .split(|b| !b.is_ascii_alphanumeric() && *b != b'_')
                        .any(|s| s == b"unsafe")
                    {
                        unsafe_lines.push(i + 1);
                    }
                } else if let Some(l) = line.trim_ascii_start().strip_prefix(b"#") {
                    let l = String::from_utf8_lossy(l.trim_ascii_start());
                    if let Some(arg) = l.strip_prefix("include") {
                        let arg = arg.trim_start();
                        let end = match arg.as_bytes().first() {
                            Some(b'<') => '>',
                            Some(b'"') => '"',
                            _ => {
                                includes.insert(format!("?{arg}"));
                                continue;
                            }
                        };
                        includes.insert(arg[1..].split(end).next().unwrap_or("").to_owned());
                    }
                }
            }
        }
        emit(File {
            path: rel.to_owned(),
            subsystem: rel.split_once('/').map_or(".", |(s, _)| s).to_owned(),
            language: lang.into(),
            sha256: sha(&bytes),
            bytes: bytes.len() as u64,
            executable: !meta.is_symlink() && meta.permissions().mode() & 0o111 != 0,
            status: if lang == "Rust" {
                "upstream-rust-unaudited"
            } else {
                "unassessed"
            }
            .into(),
            includes,
            unsafe_lines,
            test_hint: rel.contains("test") || rel.contains("kunit"),
        })?;
    }
    Ok(())
}

use std::io;
pub fn scan(root: &Path, dest: &Path, config: Option<&Path>) -> Result<()> {
    let root = root.canonicalize()?;
    let dir = parent(dest).canonicalize()?;
    ensure!(
        !dir.starts_with(&root),
        "write the registry outside the source tree"
    );
    ensure!(!dest.try_exists()?, "registry already exists");
    let mut out = NamedTempFile::new_in(dir)?;
    let mut summary = Summary {
        schema: 1,
        config_sha256: config.map(fs::read).transpose()?.as_deref().map(sha),
        ..Default::default()
    };
    let mut writer = BufWriter::new(&mut out);
    let mut digest = Sha256::new();
    walk(&root, &root, &mut |file| {
        summary.files += 1;
        summary.bytes += file.bytes;
        *summary.languages.entry(file.language.clone()).or_default() += 1;
        *summary
            .subsystems
            .entry(file.subsystem.clone())
            .or_default() += 1;
        let row = serde_json::to_vec(&file)?;
        digest.update(&row);
        digest.update(b"\n");
        writer.write_all(&row)?;
        writer.write_all(b"\n")?;
        Ok(())
    })?;
    ensure!(summary.files > 0, "empty tree");
    summary.records_sha256 = format!("{:x}", digest.finalize());
    writeln!(writer, "{}", serde_json::to_string(&summary)?)?;
    writer.flush()?;
    drop(writer);
    out.persist_noclobber(dest)?;
    println!("{}", serde_json::to_string_pretty(&summary)?);
    Ok(())
}

#[derive(PartialEq)]
pub(crate) struct Entry {
    row: String,
    pub source: String,
    pub language: String,
    includes: BTreeSet<String>,
}
type Index = BTreeMap<String, Entry>;
pub(crate) fn load(path: &str) -> Result<(Summary, Index)> {
    let mut rows = BufReader::new(fs::File::open(path)?).lines().peekable();
    let mut digest = Sha256::new();
    let mut files = Index::new();
    loop {
        let line = rows.next().context("missing registry footer")??;
        if rows.peek().is_none() {
            let s: Summary = serde_json::from_str(&line)?;
            ensure!(
                s.schema == 1
                    && s.files == files.len()
                    && s.records_sha256 == format!("{:x}", digest.finalize()),
                "incomplete or inconsistent registry: {path}"
            );
            return Ok((s, files));
        }
        digest.update(&line);
        digest.update(b"\n");
        let f: File = serde_json::from_str(&line)?;
        ensure!(
            files
                .insert(
                    f.path,
                    Entry {
                        row: sha(line.as_bytes()),
                        source: f.sha256,
                        language: f.language,
                        includes: f.includes
                    }
                )
                .is_none(),
            "duplicate registry path"
        );
    }
}

// Deliberately over-approximate: a basename collision invalidates both users.
// A negative result is not evidence that an unchanged component is safe.
pub fn changes(old: &str, new: &str) -> Result<()> {
    let (a, before) = load(old)?;
    let (b, after) = load(new)?;
    let mut changed = BTreeSet::new();
    let mut users: BTreeMap<&str, BTreeSet<&str>> = BTreeMap::new();
    for (path, entry) in before.iter().chain(after.iter()) {
        if before.get(path) != after.get(path) {
            changed.insert(path.as_str());
        }
        for name in &entry.includes {
            users
                .entry(name.rsplit('/').next().unwrap())
                .or_default()
                .insert(path);
        }
    }
    let mut affected = changed.clone();
    let mut queue = VecDeque::from_iter(changed.iter().copied());
    while let Some(path) = queue.pop_front() {
        if let Some(paths) = users.get(path.rsplit('/').next().unwrap()) {
            for p in paths {
                if affected.insert(p) {
                    queue.push_back(*p);
                }
            }
        }
    }
    let config_changed = a.config_sha256 != b.config_sha256;
    let result = serde_json::json!({
        "from":a.records_sha256, "to":b.records_sha256, "config_changed":config_changed,
        "changed":changed, "possibly_affected":affected,
        "require_revalidation":config_changed || !changed.is_empty(),
        "scope":"literal include hints only; rerun Kbuild and call analysis before reuse"
    });
    println!("{}", serde_json::to_string_pretty(&result)?);
    Ok(())
}
