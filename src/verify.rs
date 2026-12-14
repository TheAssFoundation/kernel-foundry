// SPDX-License-Identifier: GPL-2.0-only
//! Independent, bounded x86-64 scalar comparison. No arguments from a compile
//! database and no execution of a generated Cargo project or build script.
use crate::{convert::check_object, parent, queue::Snapshot, sha};
use anyhow::{Context, Result, bail, ensure};
use serde::Deserialize;
use serde_json::json;
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::Path,
    process::Command,
};
use tempfile::NamedTempFile;

#[derive(Deserialize)]
struct Candidate {
    schema: u32,
    backend: String,
    object_sha256: String,
    rust_sha256: String,
    abi_symbols: BTreeSet<String>,
    units: Vec<Input>,
}
#[derive(Deserialize)]
struct Input {
    path: String,
    sha256: String,
    functions: Vec<Signature>,
    primary_definitions: BTreeSet<String>,
    translation: Option<Draft>,
}
#[derive(Deserialize)]
struct Draft {
    raw_file: String,
    raw_sha256: String,
}
#[derive(Deserialize)]
struct Signature {
    name: String,
    internal: bool,
    result: String,
    parameters: Vec<String>,
}

fn c_type(t: &str) -> Result<&'static str> {
    Ok(match t {
        "u64" => "uint64_t",
        "u32" => "uint32_t",
        "u16" => "uint16_t",
        "u8" => "uint8_t",
        "i64" => "int64_t",
        "i32" => "int32_t",
        "i16" => "int16_t",
        "i8" => "int8_t",
        _ => bail!("not an integer ABI: {t}"),
    })
}

fn driver(idx: usize, f: &Signature) -> Result<String> {
    let name = &f.name;
    ensure!(
        !name.is_empty() && name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_'),
        "bad symbol"
    );
    ensure!(f.parameters.len() <= 8, "more than eight arguments");
    let ret = c_type(&f.result)?;
    let ts = f
        .parameters
        .iter()
        .map(|t| c_type(t))
        .collect::<Result<Vec<_>>>()?;
    let params = if ts.is_empty() {
        "void".into()
    } else {
        ts.join(", ")
    };
    let args = ts
        .iter()
        .enumerate()
        .map(|(i, t)| format!("({t})words[{i}][i]"))
        .collect::<Vec<_>>()
        .join(", ");
    Ok(format!(
        r#"
extern {ret} ref_{name}({params}), rs_{name}({params});
__attribute__((noinline,noclone))
static int64_t run_{idx}({ret} (*fn)({params})) {{
    uint64_t sum=0;
    int64_t start=now();
    for(unsigned i=0;i<N;i++) sum += (uint64_t)fn({args});
    sink=sum;
    return now()-start;
}}
static int test_{idx}(void) {{
    for(unsigned i=0;i<N;i++) {{
        {ret} a=ref_{name}({args}), b=rs_{name}({args});
        if(a!=b) {{ printf("mismatch %u %llu %llu\n",i,(unsigned long long)a,(unsigned long long)b);return 1; }}
    }}
    for(int round=-2;round<21;round++) {{
        int64_t ns[2]; uint64_t sums[2];
        for(int j=0;j<2;j++) {{
            int side=(round+j)&1;
            ns[side]=run_{idx}(side ? rs_{name} : ref_{name});
            sums[side]=sink;
        }}
        if(sums[0]!=sums[1]) return 2;
        if(round>=0) printf("%lld %lld\n",(long long)ns[0],(long long)ns[1]);
    }}
    return 0;
}}
"#
    ))
}

const PRELUDE: &str = r#"
#include <stdint.h>
#include <time.h>
#include <stdio.h>
#include <stdlib.h>
enum { N=65536 };
static uint64_t words[8][N];
static volatile uint64_t sink;
static int64_t now(void) {
    struct timespec tv;
    if(clock_gettime(CLOCK_THREAD_CPUTIME_ID,&tv)) exit(3);
    return (int64_t)tv.tv_sec * 1000000000 + tv.tv_nsec;
}
static void fill(void) {
    uint64_t v=0x8764ac2ba60f9947ULL;
    static const uint64_t edges[]={0,1,2,3,7,8,15,16,31,32,63,64,127,128,255,256,32767,32768,
        65535,65536,0x7fffffff,0x80000000,0xffffffff,0x100000000ULL,INT64_MAX,1ULL<<63,UINT64_MAX-1,UINT64_MAX};
    unsigned count=sizeof edges / sizeof edges[0];
    for(unsigned p=0;p<8;p++) for(unsigned i=0;i<N;i++){
        v^=v>>12;v^=v<<25;v^=v>>27;
        uint64_t x=v*2685821657736338717ULL;
        words[p][i]=i<count*count ? edges[(p%2 ? i/count : i)%count] : i%2 ? x : x&63;
    }
}
"#;

fn checked(cmd: &mut Command) -> Result<()> {
    let status = cmd.status()?;
    ensure!(status.success(), "{cmd:?}: {status}");
    Ok(())
}

pub fn run(dir: &Path, queue: Option<&Path>, report: &Path) -> Result<()> {
    ensure!(!report.try_exists()?, "receipt already exists");
    let bytes = fs::read(dir.join("candidate.json"))?;
    let c: Candidate = serde_json::from_slice(&bytes)?;
    ensure!(
        c.schema == 1
            && !c.units.is_empty()
            && !c.abi_symbols.is_empty()
            && matches!(c.backend.as_str(), "convert" | "lower"),
        "empty or unknown manifest"
    );
    ensure!(
        sha(&fs::read(dir.join("candidate.rs"))?) == c.rust_sha256,
        "candidate source changed"
    );
    let scratch = tempfile::tempdir()?;
    let work = scratch.path();
    let rust = work.join("candidate.o");
    fs::copy(dir.join("candidate.o"), &rust)?;
    ensure!(
        sha(&fs::read(&rust)?) == c.object_sha256,
        "candidate object changed"
    );
    let mut names = BTreeSet::new();
    let mut private = Vec::new();
    let mut generated = String::from(PRELUDE);
    let mut main = String::from("int main(void){fill();\n");
    let mut order = vec![];
    let mut reference = vec![];
    let mut objects = vec![];
    let snapshot = queue.map(Snapshot::load).transpose()?;
    let flags = [
        "-O2",
        "-fno-pie",
        "-ffreestanding",
        "-fno-strict-overflow",
        "-fno-asynchronous-unwind-tables",
        "-mno-red-zone",
        "-std=gnu11",
        "-x",
        "cpp-output",
        "-c",
    ];
    for (idx, u) in c.units.iter().enumerate() {
        let input = fs::read(&u.path)?;
        ensure!(sha(&input) == u.sha256, "input changed: {}", u.path);
        if c.backend == "convert" {
            let raw = u
                .translation
                .as_ref()
                .context("missing C2Rust translation")?;
            ensure!(
                raw.raw_file == format!("raw/{idx}.rs")
                    && sha(&fs::read(dir.join(&raw.raw_file))?) == raw.raw_sha256,
                "draft changed: {}",
                u.path
            );
        }
        ensure!(
            !u.functions.is_empty()
                && u.functions.len() == u.primary_definitions.len()
                && u.functions
                    .iter()
                    .map(|f| &f.name)
                    .collect::<BTreeSet<_>>()
                    .into_iter()
                    .eq(u.primary_definitions.iter()),
            "incomplete function manifest: {}",
            u.path
        );
        let mut globals = BTreeSet::new();
        for f in &u.functions {
            if f.internal {
                private.push(&f.name);
                continue;
            }
            ensure!(names.insert(f.name.as_str()), "duplicate public symbol");
            globals.insert(f.name.as_str());
            let n = order.len();
            generated += &driver(n, f)?;
            main += &format!("if(test_{n}()) return 1;\n");
            order.push(&f.name);
        }
        let path = work.join(format!("unit{idx}.i"));
        let object = work.join(format!("unit{idx}.o"));
        if let Some(view) = &snapshot {
            fs::write(
                &object,
                view.reference(Path::new(&u.path), &u.sha256, &globals)?,
            )?;
        } else {
            fs::write(&path, input)?;
            checked(
                Command::new("gcc")
                    .args(flags)
                    .arg(&path)
                    .arg("-o")
                    .arg(&object),
            )?;
        }
        reference.push(sha(&fs::read(&object)?));
        objects.push(object);
    }
    ensure!(
        names
            .iter()
            .copied()
            .eq(c.abi_symbols.iter().map(String::as_str)),
        "incomplete ABI list"
    );
    check_object(&rust, &names)?;
    let baseline = work.join("original.o");
    checked(
        Command::new("ld")
            .args(["-r", "-o"])
            .arg(&baseline)
            .args(objects),
    )?;
    check_object(&baseline, &names)?;
    for (prefix, object) in [("ref_", &baseline), ("rs_", &rust)] {
        checked(
            Command::new("objcopy")
                .arg(format!("--prefix-symbols={prefix}"))
                .arg(object),
        )?;
    }
    generated += &main;
    generated += "return 0;}\n";
    fs::write(work.join("driver.c"), &generated)?;
    checked(Command::new("gcc").current_dir(work).args([
        "-O2",
        "-static",
        "-no-pie",
        "driver.c",
        "original.o",
        "candidate.o",
        "-o",
        "probe",
    ]))?;
    let run = Command::new("timeout")
        .args([
            "45",
            "bwrap",
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--clearenv",
            "--ro-bind",
        ])
        .arg(work.join("probe"))
        .args(["/probe", "--", "/probe"])
        .output()?;
    ensure!(
        run.status.success(),
        "isolated comparison failed: {}: {} {}",
        run.status,
        String::from_utf8_lossy(&run.stderr),
        String::from_utf8_lossy(&run.stdout)
            .lines()
            .last()
            .unwrap_or("")
    );
    let stdout = String::from_utf8(run.stdout)?;
    let mut lines = stdout.lines();
    let mut pass = true;
    let mut results = BTreeMap::new();
    for name in order {
        let mut samples = vec![];
        let mut ratios = vec![];
        for _ in 0..21 {
            let line = lines.next().context("missing comparison sample")?;
            let (a, b) = line.split_once(' ').context("malformed sample")?;
            let (a, b) = (a.parse::<u64>()?, b.parse::<u64>()?);
            ensure!(a > 0 && b > 0, "empty timing sample");
            samples.push([a, b]);
            ratios.push(b as f64 / a as f64);
        }
        ratios.sort_by(f64::total_cmp);
        let good = ratios[14] <= 1.0;
        pass &= good;
        println!(
            "{name}: 65536 matches, Rust/C CPU median={:.4}, upper={:.4}",
            ratios[10], ratios[14]
        );
        results.insert(name,json!({"matches":65536,"pairs_ns":samples,"median":ratios[10],"upper":ratios[14],"performance_pass":good}));
    }
    ensure!(lines.next().is_none(), "unexpected comparison output");
    let verdict = json!({"schema":1,"promotable":false,"sample_gate":pass,"functions":results,
        "private_functions_not_independently_tested":private,"reference_flags":snapshot.is_none().then_some(flags),
        "kbuild":snapshot.as_ref().map(Snapshot::identity),"reference_objects":reference,
        "manifest_sha256":sha(&bytes),"object_sha256":c.object_sha256,"driver_sha256":sha(generated.as_bytes()),
        "scope":"isolated scalar sample; input preconditions not inferred. No proof of equivalence or guest integration."});
    let tmp = NamedTempFile::new_in(parent(report))?;
    fs::write(tmp.path(), serde_json::to_vec_pretty(&verdict)?)?;
    tmp.persist_noclobber(report)?;
    ensure!(pass, "per-symbol benchmark failed; receipt retained");
    Ok(())
}
