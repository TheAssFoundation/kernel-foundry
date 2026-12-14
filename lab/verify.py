# SPDX-License-Identifier: GPL-2.0-only
"""Check input identities, kernel linkage and matched guest evidence."""
import hashlib
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys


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
    require(meta["abi_symbols"] == ["int_pow", "int_sqrt"] and not meta["unresolved_symbols"],
            "unexpected ABI surface")
    require(meta["object_sha256"] == digest("candidate/candidate.o") and
            meta["rust_sha256"] == digest("candidate/candidate.rs"), "candidate changed")
    require(len(meta["units"]) == 2, "expected two configured units")
    for unit, symbol, args, export in zip(meta["units"], meta["abi_symbols"],
                                         [["u64", "u32"], ["u64"]],
                                         ["EXPORT_SYMBOL_GPL", "EXPORT_SYMBOL"]):
        require(unit["sha256"] == digest(f"build/lib/math/{symbol}.i"), f"stale {symbol} source")
        draft = unit["translation"]
        require(draft["raw_sha256"] == digest(Path("candidate") / draft["raw_file"]), "stale C2Rust draft")
        require(unit["linux_exports"] == {symbol: export}, f"{symbol} export class")
        func, = unit["functions"]
        require(func["name"] == symbol and func["result"] == "u64" and func["parameters"] == args,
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
    for name in ("int_pow", "int_sqrt"):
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


def check_parity():
    isolated = json.loads(Path("isolated.json").read_bytes())
    require(isolated["manifest_sha256"] == digest("candidate/candidate.json") and
            isolated["object_sha256"] == digest("candidate/candidate.o") and
            isolated["sample_gate"] is True, "missing or stale independent comparison")
    result = json.loads(Path("pairs.json").read_bytes())
    require(result["cases_per_symbol"] == 1262544 and result["calls_per_sample"] == 65536,
            "unexpected differential coverage")
    require(set(result["pairs_ns"]) == {"int_pow", "int_sqrt"}, "missing benchmark")
    passed = True
    for name, samples in result["pairs_ns"].items():
        require(len(samples) == 21 and all(a > 0 and b > 0 for a, b in samples), "invalid samples")
        ratios = sorted(b / a for a, b in samples)
        # One-sided nonparametric upper bound for a paired median, 21 pairs.
        # P(Binomial(21,0.5) >= 15) = 0.0392. No slowdown allowance.
        good = ratios[14] <= 1
        passed &= good
        print(f"{name}: {result['cases_per_symbol']} matches, Rust/C paired CPU "
              f"median={statistics.median(ratios):.4f} upper={ratios[14]:.4f} "
              f"{'PASS' if good else 'BLOCKED'}")
    require(passed, "performance gate failed")


if __name__ == "__main__":
    check_inputs()
    if sys.argv[1] == "linked":
        check_linked()
    elif sys.argv[1] == "parity":
        check_parity()
    else:
        require(sys.argv[1] == "inputs", "unknown verification step")
