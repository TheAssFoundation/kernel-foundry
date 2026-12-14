# SPDX-License-Identifier: GPL-2.0-only
"""Check isolated byte folds from two explicitly requested Kbuild objects.

These are not enabled by the tiny guest config. Retain their Linux export
and module metadata as outstanding work, never label these units replaced.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from verify import digest, ratios_for, require


def run(*args):
    return subprocess.check_output(args)


def extract(stem, pin, dest):
    source = Path(f"linux-7.3.8/lib/crc/{stem}.c")
    require(digest(source) == pin, f"review changed source: {stem}")
    text = source.read_text()
    core = re.sub(r"/\*.*?\*/", "", text[text.index("static const"):text.index("EXPORT_SYMBOL")],
                  flags=re.S)
    configured = Path(f"build/lib/crc/{stem}.i").read_text()
    for declaration in ("unsigned char __u8", "unsigned short __u16", "__u8 u8", "__u16 u16",
                        "unsigned long __kernel_ulong_t", "__kernel_ulong_t __kernel_size_t",
                        "__kernel_size_t size_t"):
        require(f"typedef {declaration};" in configured.splitlines(), f"missing {declaration}")
    primary = configured[configured.rindex("static const u"):configured.rindex("extern typeof(")]
    primary = re.sub(r"^#.*$", "", primary, flags=re.M)
    require(primary.split() == core.split(), f"configured definition differs: {stem}")
    with dest.open("x") as out:
        out.write("typedef unsigned char u8; typedef unsigned short u16; typedef unsigned long size_t;\n")
        out.write(primary)


def retained_inputs(stem, pin, dest):
    """Check the preprocessed stream against previously pinned Kbuild inputs."""
    project = Path(os.environ["FOUNDRY_ROOT"])
    path = project / "evidence/7.3.8/folds" / stem / "direct.json"
    prior = json.loads(path.read_bytes())
    require(prior["source_sha256"] == pin, "archived source mismatch")
    names = (f"{stem}.o", f"{stem}.i", f".{stem}.o.cmd", f".{stem}.i.cmd")
    inputs = [dest, Path("build/.config")] + [Path("build/lib/crc") / name for name in names]
    for item in inputs:
        item.parent.mkdir(parents=True, exist_ok=True)
        if not item.exists():
            shutil.copyfile(project / "out/three-symbol-7.3.8" / item, item)
        require(digest(item) == prior["sha256"][str(item)], f"stale archived {item}")
    return prior


def compare(stem, pin, retained):
    subprocess.run(["src/tools/pressure"], check=True)
    root = Path("folds") / stem
    root.mkdir()
    src = root / "core.c"
    if retained:
        prior = retained_inputs(stem, pin, src)
    else:
        extract(stem, pin, src)
    out = root / "rust"
    obj = Path(f"build/lib/crc/{stem}.o")
    configured = obj.with_suffix(".i")
    subprocess.run(["target/debug/kernel-foundry", "borrow", out, configured], check=True)
    manifest = json.loads((out / "borrowed.json").read_bytes())
    symbol = "crc16" if stem == "crc16" else "crc7_be"
    full = manifest["configured"]
    require(manifest["name"] == full["symbol"] == symbol and manifest["input_sha256"] == digest(configured)
            and full["object_sha256"] == digest(obj) and full["export"] == "EXPORT_SYMBOL"
            and full["declarations_sha256"] == digest(out / "declarations.jsonl")
            and manifest["translation"]["input_sha256"] == digest(out / "fold.c")
            and (out / "fold.c").read_text().split() == src.read_text().split(),
            "configured projection differs from original source or object")
    lib = out / "libborrowed.rlib"
    member, = [line for line in run("ar", "t", lib).decode().splitlines() if line.endswith(".o")]
    require(run("ar", "p", lib, member) == (out / "borrowed.o").read_bytes(), "rlib object mismatch")
    paths = [obj, obj.with_suffix(".i"), obj.with_name(f".{stem}.o.cmd"), obj.with_name(f".{stem}.i.cmd"),
             "build/.config", "src/lab/fold_probe.rs", "src/lab/folds.py", lib, out / "borrowed.json",
             out / "borrowed.rs", out / "borrowed.o", out / "raw/0.rs", out / "declarations.jsonl",
             out / "fold.c", src]
    hashes = {str(p): digest(p) for p in paths}
    if retained:
        for file in ("borrowed.rs", "borrowed.o"):
            key = str(out / file)
            require(hashes[key] == prior["sha256"][key], f"reconstruction changed: {key}")
    subprocess.run(["src/tools/pressure"], check=True)
    exe = root / "probe"
    run("rustc", "--edition=2024", "-O", "-Dwarnings", "-Cpanic=abort", "-Crelocation-model=static",
        "-Ctarget-feature=+crt-static", "--cfg", stem, "--extern", f"borrowed={lib}",
        f"-Clink-arg={obj}", "src/lab/fold_probe.rs", "-o", exe)
    lines = run("timeout", "45", "bwrap", "--unshare-all", "--die-with-parent", "--new-session",
                "--clearenv", "--ro-bind", exe.resolve(), "/probe", "--", "/probe").decode().splitlines()
    require(len(lines) == 43 and int(lines[0]) == (65536 if stem == "crc16" else 256) * 257 + 65536,
            "incomplete coverage")
    require(all(digest(p) == h for p, h in hashes.items()), "changed benchmark input")
    receipt = {"symbol": symbol, "source_sha256": pin, "sha256": hashes, "matches": int(lines[0]),
               "reference": "archived Kbuild inputs and original core" if retained else "fresh Kbuild and upstream C",
               "dispatch": "specialized loops directly calling the C or Rust implementation",
               "split_stream_checks": 65536, "coverage": "all states x empty and every single byte; "
               "all lengths 0..4096 plus random, 64 offsets", "benchmarks": {}, "promotable": False,
               "scope": "Kbuild .o vs safe Rust rlib, no kernel ABI, metadata transfer or guest linkage"}
    for label, start, calls in [("1-32 bytes", 1, 32768), ("1024-4096 bytes", 22, 512)]:
        pairs = [list(map(int, row.split())) for row in lines[start:start+21]]
        ratios = ratios_for(pairs)
        receipt["benchmarks"][label] = {"calls": calls, "pairs_ns": pairs, "median": ratios[10],
                                         "upper": ratios[14], "pass": ratios[14] <= 1}
        print(f"{symbol}: {lines[0]} matches, {label} median={ratios[10]:.4f} upper={ratios[14]:.4f}")
    with (root / "receipt.json").open("x") as f:
        json.dump(receipt, f, indent=2)
    return all(group["pass"] for group in receipt["benchmarks"].values())


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["--retained"]), "usage: folds.py [--retained]")
    Path("folds").mkdir()
    passed = [compare(stem, pin, bool(sys.argv[1:])) for stem, pin in [
        ("crc16", "e2916771fef3d5a2bc6ae18740dffb2ded44e1e08e117a9c7d4b8bd27cd45fda"),
        ("crc7", "9f7d560bd9a699e0e6f45aa8846463ab0fba1f7d642195869001acd87abc5065")]]
    require(all(passed), "byte fold performance gate failed; receipts retained")
