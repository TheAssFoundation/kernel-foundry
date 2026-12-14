// SPDX-License-Identifier: GPL-2.0-only
//! Join two independent denominators: every upstream path and every observed
//! Kbuild object. Attempt closed, preprocessed groups serially. One failure
//! never makes the rest of the inventory invisible.
use crate::{borrow, convert, inventory, parent, queue::Snapshot, sha, verify};
use anyhow::{Context, Result, ensure};
use rustix::fs::{CWD, RenameFlags, renameat_with};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    io::{BufWriter, Write},
    path::Path,
};

fn strings(v: &Value) -> Result<impl Iterator<Item = &str>> {
    let list = v.as_array().context("missing queue list")?;
    ensure!(list.iter().all(Value::is_string), "non-string queue entry");
    Ok(list.iter().filter_map(Value::as_str))
}

struct Group {
    inputs: Vec<String>,
    table_object: bool,
}

fn group(queue: &Snapshot, eligible: &BTreeSet<&str>, start: &str) -> Result<Group> {
    let objects = queue.objects()?;
    let mut pending = vec![start];
    let mut visited = BTreeSet::new();
    let mut inputs = vec![];
    let mut table_object = false;
    while let Some(key) = pending.pop() {
        if !visited.insert(key) {
            continue;
        }
        ensure!(eligible.contains(key), "missing eligible dependency: {key}");
        let rec = &objects[key];
        ensure!(
            rec["unresolved"] == json!([]),
            "unresolved symbols in {key}: {}",
            rec["unresolved"]
        );
        let path = queue.input(key)?;
        let digest = sha(&fs::read(&path)?);
        let names = strings(&rec["global_text"])?.collect();
        // Check configuration, original source, object and Kbuild records
        // before invoking a compiler, even for a subsequently rejected unit.
        let bytes = queue.reference(&path, &digest, &names)?;
        if key == start {
            table_object = borrow::is_table_object(&bytes);
        }
        inputs.push(path.to_str().context("non-UTF8 input")?.to_owned());
        pending.extend(strings(&rec["depends_on"])?);
    }
    Ok(Group {
        inputs,
        table_object,
    })
}

fn attempt(dir: &Path, group: Group, queue: &Path) -> Result<Value> {
    if let [one] = group.inputs.as_slice()
        && group.table_object
    {
        let input = Path::new(one);
        borrow::run(input, dir)?;
        let bytes = fs::read(dir.join("borrowed.json"))?;
        let meta: Value = serde_json::from_slice(&bytes)?;
        let symbol = meta["name"].as_str().context("missing fold name")?;
        let digest = meta["input_sha256"]
            .as_str()
            .context("missing fold digest")?;
        let object = Snapshot::load(queue)?.reference(input, digest, &BTreeSet::from([symbol]))?;
        ensure!(
            sha(&object) == meta["configured"]["object_sha256"],
            "fold reference changed"
        );
        return Ok(json!({"status":"borrowed-rust-only","symbols":[symbol],
            "manifest_sha256":sha(&bytes),"open":meta["open"]}));
    }
    convert::run("convert", dir, &group.inputs)?;
    let manifest = fs::read(dir.join("candidate.json"))?;
    let meta: Value = serde_json::from_slice(&manifest)?;
    let mut checks = BTreeMap::new();
    let mut pass = true;
    for (label, source) in [("configured", Some(queue)), ("independent", None)] {
        let receipt = dir.join(format!("{label}.json"));
        let result = verify::run(dir, source, &receipt);
        pass &= result.is_ok();
        checks.insert(
            label,
            json!({"passed":result.is_ok(),
            "error":result.err().map(|e|format!("{e:#}")),
            "receipt_sha256":if receipt.is_file(){Some(sha(&fs::read(receipt)?))}else{None}}),
        );
    }
    Ok(
        json!({"status":if pass {"sampled-public-abi"}else{"verification-blocked"},
        "symbols":meta["abi_symbols"],"manifest_sha256":sha(&manifest),"checks":checks}),
    )
}

pub fn run(registry: &str, queue_path: &Path, dest: &Path) -> Result<()> {
    ensure!(!dest.try_exists()?, "refusing to replace sweep");
    let (inventory, files) = inventory::load(registry)?;
    let queue = Snapshot::load(queue_path)?;
    let identity = queue.identity();
    ensure!(
        identity["config_sha256"] == serde_json::to_value(inventory.config_sha256)?,
        "queue and inventory must have the same configuration"
    );
    let stage = tempfile::tempdir_in(parent(dest))?;
    let objects = queue.objects()?;
    let mut by_source: BTreeMap<&str, Vec<&str>> = BTreeMap::new();
    let mut rows = BTreeMap::new();
    let mut eligible = BTreeSet::new();
    for (key, rec) in objects {
        let mut status = rec["status"].as_str().context("missing queue status")?;
        if let Some(path) = rec["source"].as_str() {
            by_source.entry(path).or_default().push(key);
            status = match files.get(path) {
                None => "outside-upstream-inventory",
                Some(f) if rec["source_sha256"] != f.source => "changed-since-inventory",
                Some(_) if status != "C-pending" => status,
                Some(_) if !rec["preprocessed_sha256"].is_string() => "needs-kbuild-i",
                Some(_) => {
                    eligible.insert(key.as_str());
                    "ready-to-attempt"
                }
            };
        }
        rows.insert(
            key.as_str(),
            json!({"status":status,"source":rec["source"]}),
        );
    }
    for (id, &key) in eligible.iter().enumerate() {
        let subdir = format!("group-{id:05}");
        let dir = stage.path().join(&subdir);
        let mut result = match group(&queue, &eligible, key) {
            Err(e) => json!({"status":"prerequisite-blocked","reason":format!("{e:#}")}),
            Ok(group) => match attempt(&dir, group, queue_path) {
                Err(e) => json!({"status":"conversion-blocked","reason":format!("{e:#}")}),
                Ok(mut evidence) => {
                    evidence["directory"] = json!(subdir);
                    evidence
                }
            },
        };
        result["source"] = objects[key]["source"].clone();
        rows.insert(key, result);
    }
    let mut counts = BTreeMap::new();
    for row in rows.values() {
        *counts
            .entry(row["status"].as_str().context("missing disposition")?)
            .or_insert(0usize) += 1;
    }
    let mut coverage = BufWriter::new(fs::File::create(stage.path().join("coverage.jsonl"))?);
    let mut unobserved_c = 0usize;
    for (path, f) in &files {
        let keys = by_source
            .get(path.as_str())
            .map(Vec::as_slice)
            .unwrap_or_default();
        if f.language == "C" && keys.is_empty() {
            unobserved_c += 1;
        }
        serde_json::to_writer(
            &mut coverage,
            &json!({"source":path,"language":f.language,"objects":keys,
            "status":if keys.is_empty(){"unobserved-by-queue"}else{"see-object-dispositions"}}),
        )?;
        coverage.write_all(b"\n")?;
    }
    coverage.flush()?;
    drop(coverage);
    ensure!(
        Snapshot::load(queue_path)?.identity() == identity,
        "queue changed during sweep"
    );
    let summary = json!({"source_entries":files.len(),"unobserved_c":unobserved_c,"objects":objects.len(),
            "preprocessed_groups":eligible.len(),"dispositions":counts});
    let report = json!({"schema":1,"promotable":false,"summary":summary,"objects":rows,
        "inventory_sha256":inventory.records_sha256,"snapshot":identity,
        "coverage_sha256":sha(&fs::read(stage.path().join("coverage.jsonl"))?),
        "scope":"Each group is independent. ELF hints can miss calls. Sampled public ABI is not approval, private coverage, full link or runtime evidence."});
    fs::write(
        stage.path().join("sweep.json"),
        serde_json::to_vec_pretty(&report)?,
    )?;
    renameat_with(CWD, stage.path(), CWD, dest, RenameFlags::NOREPLACE)?;
    println!("{}", serde_json::to_string_pretty(&summary)?);
    Ok(())
}
