# SPDX-License-Identifier: GPL-2.0-only
"""Check input identities, kernel linkage and matched guest evidence."""
import hashlib
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys

CONTRACTS = {
    "int_pow": ("lib/math/int_pow", ["u64", "u32"], "u64", "EXPORT_SYMBOL_GPL"),
    "int_sqrt": ("lib/math/int_sqrt", ["u64"], "u64", "EXPORT_SYMBOL"),
    "num_digits": ("arch/x86/lib/misc", ["i32"], "i32", None),
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require(test, reason):
    if not test:
        raise SystemExit(reason)


def instructions(file, name):
    text = subprocess.check_output(["objdump", "-dw", "--disassemble=" + name, file], text=True)
    require(text.count(f"<{name}>:") == 1, f"{file}: missing or duplicate {name}")
    code = b"".join(bytes.fromhex(row) for row in
                    re.findall(r"^\s*[a-f0-9]+:\s+((?:[a-f0-9]{2} )+)", text, re.M))
    require(code, f"{file}: could not read {name}")
    return code


def check_inputs():
    meta = json.loads(Path("candidate/candidate.json").read_bytes())
    require(meta["backend"] == "convert", "lab requires the C2Rust reconstruction")
    require(meta["abi_symbols"] == sorted(CONTRACTS) and not meta["unresolved_symbols"],
            "unexpected ABI surface")
    require(meta["object_sha256"] == digest("candidate/candidate.o") and
            meta["rust_sha256"] == digest("candidate/candidate.rs"), "candidate changed")
    require(len(meta["units"]) == len(CONTRACTS), "unexpected configured units")
    for index, (unit, symbol) in enumerate(zip(meta["units"], CONTRACTS)):
        path, args, result, export = CONTRACTS[symbol]
        require(unit["path"] == f"build/{path}.i" and unit["sha256"] == digest(unit["path"]),
                f"stale {symbol} source")
        draft = unit["translation"]
        require(draft["raw_file"] == f"raw/{index}.rs" and
                draft["raw_sha256"] == digest(Path("candidate") / draft["raw_file"]), "stale C2Rust draft")
        require(unit["linux_exports"] == ({symbol: export} if export else {}), f"{symbol} export class")
        func, = unit["functions"]
        require(unit["primary_definitions"] == [symbol] and func["name"] == symbol and
                func["result"] == result and func["parameters"] == args and not func["internal"],
                f"{symbol} ABI")
    require(json.loads(Path("inventory.json").read_bytes())["config_sha256"] == digest("build/.config"),
            "registry belongs to a different configuration")


def section(file, name):
    table = subprocess.check_output(["objdump", "-h", file], text=True)
    for row in table.splitlines():
        fields = row.split()
        if len(fields) >= 6 and fields[0].isdigit() and fields[1] == name:
            size, address, offset = (int(fields[i], 16) for i in (2, 3, 5))
            return address, Path(file).read_bytes()[offset:offset+size]
    raise SystemExit(f"{file}: missing {name}")


def check_linked():
    base, rodata = section("build/vmlinux", ".rodata")
    sections = subprocess.check_output(["readelf", "-SW", "build/vmlinux"], text=True)
    require(".eh_frame" not in sections, "unexpected linked unwinding metadata")
    for name in CONTRACTS:
        source = "candidate/candidate.o"
        obj = bytearray(instructions(source, name))
        linked = instructions("build/vmlinux", name)
        # u64::isqrt references a readonly table. Check each absolute kernel
        # relocation against the actual table bytes before comparing opcodes.
        relocs = subprocess.check_output(["objdump", "-r", "-j", ".text." + name, source], text=True)
        for line in relocs.splitlines():
            if not re.match(r"^[0-9a-f]+\s+R_", line):
                continue
            off, kind, value = line.split()
            target, _, addend = value.partition("+")
            require(kind == "R_X86_64_32S" and target.startswith(".rodata."), f"unexpected relocation: {line}")
            off = int(off, 16)
            require(off+4 <= len(linked) and obj[off:off+4] == bytes(4), "invalid relocation offset")
            ptr = int.from_bytes(linked[off:off+4], "little", signed=True) & ((1 << 64) - 1)
            _, table = section(source, target)
            pos = ptr - int(addend or "0", 0) - base
            require(pos >= 0 and table and rodata[pos:pos+len(table)] == table, "wrong linked lookup table")
            obj[off:off+4] = linked[off:off+4]
        require(linked == obj, f"{name} linked body mismatch")
        print(f"{name}: {len(obj)} linked bytes match relocated Rust, sha256={hashlib.sha256(obj).hexdigest()}")


def ratios_for(samples):
    require(len(samples) == 21 and all(type(a) is int and type(b) is int and a > 0 and b > 0
                                      for a, b in samples), "invalid samples")
    return sorted(b / a for a, b in samples)


def check_parity():
    for file in ("isolated.json", "configured.json"):
        sample = json.loads(Path(file).read_bytes())
        require(sample["manifest_sha256"] == digest("candidate/candidate.json") and
                sample["object_sha256"] == digest("candidate/candidate.o") and
                sample["sample_gate"] is True and not sample["private_functions_not_independently_tested"]
                and set(sample["functions"]) == CONTRACTS.keys(), f"stale {file}")
        if file == "configured.json":
            require(sample["kbuild"] == {"config_sha256": digest("build/.config"),
                                         "queue_sha256": digest("queue.json")} and
                    sample["reference_objects"] == [digest(f"build/{c[0]}.o") for c in CONTRACTS.values()],
                    "stale Kbuild comparison")
        else:
            require(sample["kbuild"] is None and "-O2" in sample["reference_flags"], "wrong GCC comparison")
        for symbol, f in sample["functions"].items():
            require(f["matches"] == 65536 and ratios_for(f["pairs_ns"])[14] <= 1,
                    f"{file}: {symbol} missing matches or regression")
    result = json.loads(Path("pairs.json").read_bytes())
    require(result["cases_per_symbol"] == 1262673 and result["calls_per_sample"] == 65536,
            "unexpected differential coverage")
    require(set(result["pairs_ns"]) == CONTRACTS.keys(), "missing benchmark")
    passed = True
    for name, samples in result["pairs_ns"].items():
        ratios = ratios_for(samples)
        # One-sided nonparametric upper bound for a paired median, 21 pairs.
        # P(Binomial(21,0.5) >= 15) = 0.0392. No slowdown allowance.
        good = ratios[14] <= 1
        passed &= good
        print(f"{name}: {result['cases_per_symbol']} matches, Rust/C paired CPU "
              f"median={statistics.median(ratios):.4f} upper={ratios[14]:.4f} "
              f"{'PASS' if good else 'BLOCKED'}")
    require(passed, "performance gate failed")


def receipt():
    check_parity()
    check_linked()
    inventory = json.loads(Path("inventory.json").read_bytes())
    candidate = json.loads(Path("candidate/candidate.json").read_bytes())
    queue = json.loads(Path("queue.json").read_bytes())
    pairs = json.loads(Path("pairs.json").read_bytes())
    vectors = json.loads(Path("vectors.json").read_bytes())
    guests = {}
    for name in ("reference", "candidate"):
        hashes = {p: h for h, p in (line.split("  ", 1) for line in
                                    Path(f"{name}.boot.sha256").read_text().splitlines())}
        for path, value in hashes.items():
            if name == "reference" and path in ("build/vmlinux", "build/arch/x86/boot/bzImage"):
                continue
            require(digest(path) == value, f"{name}: stale {path}")
        guests[name] = hashes
    require(guests["reference"]["build/vmlinux"] != guests["candidate"]["build/vmlinux"],
            "identical guest kernels")
    migrations = {}
    for unit, (symbol, (stem, _, _, _)) in zip(candidate["units"], CONTRACTS.items()):
        row = queue["objects"][stem + ".o"]
        ratios = ratios_for(pairs["pairs_ns"][symbol])
        migrations[symbol] = {
            "source": row["source"], "upstream_sha256": row["source_sha256"],
            "configured_object_sha256": row["object_sha256"], "configured_input_sha256": unit["sha256"],
            "rust": f"candidate/candidate.rs::implementation::{symbol}",
            "linked_code_sha256": hashlib.sha256(instructions("build/vmlinux", symbol)).hexdigest(),
            "linked_code_bytes": len(instructions("build/vmlinux", symbol)),
            "draft_audit": unit["translation"], "native_rule": unit["native_substitutions"].get(symbol),
            "abi": unit["functions"][0], "bridge": unit["linux_exports"],
            "dependencies": row["depends_on"], "kunit_vectors": vectors.get(symbol),
            "kbuild_oracle_cases": pairs["cases_per_symbol"], "guest_cases_each": 65536,
            "rust_over_c_median": ratios[10], "rust_over_c_upper": ratios[14],
            "status": "research-guest-tested", "approved": False,
        }
    result = {
        "schema": 1, "upstream": "Linux 7.3.8", "archive_sha256": digest("upstream.tar.xz"),
        "registry_sha256": inventory["records_sha256"], "queue_summary": queue["summary"],
        "target": "x86_64 tinyconfig, single vCPU KVM, 192 MiB",
        "migrations": migrations, "guest_identities": guests,
        "evidence_sha256": {p: digest(p) for p in [
            "queue.json", "inventory.json", "vectors.json", "reference.sha256", "parity.sha256",
            "reference.members", "candidate.members", "isolated.json", "configured.json", "pairs.json",
            "candidate/candidate.json", "candidate/candidate.rs", "candidate/candidate.o"]},
        "remaining": ["other objects, headers, configurations and targets", "exhaustive behavior and branch coverage",
                      "security review", "full OS and endurance tests", "hardware tests", "owner review"],
        "promotable": False,
    }
    with Path("migration.json").open("x") as out:
        json.dump(result, out, indent=2)


if __name__ == "__main__":
    if sys.argv[1] == "reference":
        for symbol, (path, _, _, _) in CONTRACTS.items():
            require(instructions(f"build/{path}.o", symbol) == instructions("build/vmlinux", symbol),
                    f"original {symbol} did not link")
        sys.exit(0)
    check_inputs()
    if sys.argv[1] == "linked":
        check_linked()
    elif sys.argv[1] == "parity":
        check_parity()
    elif sys.argv[1] == "receipt":
        receipt()
    else:
        require(sys.argv[1] == "inputs", "unknown verification step")
