// SPDX-License-Identifier: GPL-2.0-only
#![forbid(unsafe_code)]

mod borrow;
mod c2rust;
mod convert;
mod inventory;
mod lower;
mod queue;
mod stream;
mod sweep;
mod verify;

use anyhow::{Context, Result, bail, ensure};
use sha2::{Digest, Sha256};
use std::{env, fs, io, path::Path, process::Command};
use tempfile::NamedTempFile;

const USAGE: &str = "\
kernel-foundry fetch HTTPS_URL SHA256 NEW_ARCHIVE
kernel-foundry inventory SOURCE_TREE NEW_REGISTRY.jsonl [KCONFIG]
kernel-foundry changes OLD_REGISTRY.jsonl NEW_REGISTRY.jsonl
kernel-foundry queue SOURCE_TREE KBUILD_OUTPUT NEW_QUEUE.json
kernel-foundry sweep REGISTRY.jsonl QUEUE.json NEW_DIRECTORY
kernel-foundry draft NEW_DIRECTORY UNIT.c|KBUILD.i [...]
kernel-foundry borrow NEW_DIRECTORY TABLE_FOLD.c|KBUILD.i
kernel-foundry convert NEW_DIRECTORY UNIT.c|KBUILD.i [...]
kernel-foundry lower NEW_DIRECTORY UNIT.c|KBUILD.i [...]
kernel-foundry verify CANDIDATE NEW_RECEIPT.json
kernel-foundry verify-kbuild CANDIDATE QUEUE.json NEW_RECEIPT.json

draft quarantines C2Rust output. convert reconstructs a checked no_std object
from C2Rust; lower uses Clang alone. borrow on .i also requires its .o.
Supply trusted, self-contained C or
configured x86-64 preprocessor output. Set CLANG and C2RUST_TRANSPILE for
custom tool locations. All candidates are research-only.";

fn sha(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn parent(path: &Path) -> &Path {
    path.parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."))
}

fn fetch(url: &str, digest: &str, output: &Path) -> Result<()> {
    ensure!(
        url.starts_with("https://") && !url.contains('@'),
        "use a public HTTPS source URL"
    );
    ensure!(
        digest.len() == 64 && digest.bytes().all(|b| b.is_ascii_hexdigit()),
        "expected a SHA-256 pin"
    );
    ensure!(
        !output.try_exists()?,
        "refusing to replace {}",
        output.display()
    );
    let tmp = NamedTempFile::new_in(parent(output))?;
    let status = Command::new("curl")
        .args([
            "-q",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--proto",
            "=https",
            "--max-time",
            "300",
            "--limit-rate",
            "8M",
            "--globoff",
            "--output",
        ])
        .arg(tmp.path())
        .arg("--")
        .arg(url)
        .status()?;
    ensure!(status.success(), "source download failed: {status}");
    let mut hasher = Sha256::new();
    io::copy(&mut fs::File::open(tmp.path())?, &mut hasher)?;
    let actual = format!("{:x}", hasher.finalize());
    ensure!(
        actual.eq_ignore_ascii_case(digest),
        "source hash mismatch: {actual}"
    );
    tmp.persist_noclobber(output)?;
    println!("{actual}  {}", output.display());
    Ok(())
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    match args.as_slice() {
        [cmd] if cmd == "--help" || cmd == "-h" => println!("{USAGE}"),
        [cmd, url, digest, out] if cmd == "fetch" => fetch(url, digest, Path::new(out))?,
        [cmd, root, out, opts @ ..] if cmd == "inventory" && opts.len() <= 1 => {
            inventory::scan(Path::new(root), Path::new(out), opts.first().map(Path::new))?;
        }
        [cmd, old, new] if cmd == "changes" => inventory::changes(old, new)?,
        [cmd, tree, build, out] if cmd == "queue" => {
            queue::index(Path::new(tree), Path::new(build), Path::new(out))?
        }
        [cmd, registry, queue, out] if cmd == "sweep" => {
            sweep::run(registry, Path::new(queue), Path::new(out))?
        }
        [cmd, out, input] if cmd == "borrow" => borrow::run(Path::new(input), Path::new(out))?,
        [cmd, candidate, report] if cmd == "verify" => {
            verify::run(Path::new(candidate), None, Path::new(report))?;
        }
        [cmd, candidate, queue, report] if cmd == "verify-kbuild" => {
            verify::run(
                Path::new(candidate),
                Some(Path::new(queue)),
                Path::new(report),
            )?;
        }
        [cmd, out, inputs @ ..]
            if !inputs.is_empty() && matches!(cmd.as_str(), "draft" | "convert" | "lower") =>
        {
            convert::run(cmd, Path::new(out), inputs).context("no candidate accepted")?;
        }
        _ => bail!("{USAGE}"),
    }
    Ok(())
}
