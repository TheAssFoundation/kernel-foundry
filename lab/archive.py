# SPDX-License-Identifier: GPL-2.0-only
"""Offline consistency check of the committed subset of the 7.3.8 run.

No compiler, guest or benchmark is started. Hashes are not signatures.
"""
import gzip
import hashlib
import json
from pathlib import Path
from verify import CONTRACTS, digest, ratios_for, require


ROOT = Path(__file__).resolve().parents[1] / "evidence/7.3.8"


def load(path):
    return json.loads((ROOT / path).read_bytes())


def check():
    meta = load("migration.json")
    candidate = load("candidate/candidate.json")
    require(meta["promotable"] is False and candidate["promotable"] is False, "unexpected status")
    require(set(meta["migrations"]) == CONTRACTS.keys(), "changed scope")
    for path, value in meta["evidence_sha256"].items():
        if path not in ("queue.json", "candidate/candidate.o"):
            require(digest(ROOT / path) == value, f"stale archived {path}")
    require(candidate["object_sha256"] == meta["evidence_sha256"]["candidate/candidate.o"] and
            candidate["rust_sha256"] == digest(ROOT / "candidate/candidate.rs"), "wrong candidate")
    for file in ("isolated.json", "configured.json"):
        sample = load(file)
        require(sample["manifest_sha256"] == digest(ROOT / "candidate/candidate.json") and
                sample["object_sha256"] == candidate["object_sha256"] and
                set(sample["functions"]) == CONTRACTS.keys(), f"wrong {file}")
        if file == "configured.json":
            require(sample["kbuild"]["queue_sha256"] == meta["evidence_sha256"]["queue.json"] and
                    sample["kbuild"]["config_sha256"] == load("inventory.json")["config_sha256"] and
                    sample["reference_objects"] == [meta["migrations"][n]["configured_object_sha256"]
                                                    for n in CONTRACTS], "wrong configured inputs")
        for result in sample["functions"].values():
            require(result["matches"] == 65536 and ratios_for(result["pairs_ns"])[14] <= 1,
                    "invalid standalone sample")
    pairs = load("pairs.json")
    for name, result in meta["migrations"].items():
        ratios = ratios_for(pairs["pairs_ns"][name])
        require(pairs["cases_per_symbol"] == result["kbuild_oracle_cases"] == 1262673 and
                result["rust_over_c_median"] == ratios[10] and
                result["rust_over_c_upper"] == ratios[14] <= 1, f"{name} gate")
        print(f"{name}: {pairs['cases_per_symbol']} matches; upper Rust/C {ratios[14]:.4f}")
    runs = load("stability.json")
    for side in ("reference", "candidate"):
        original = meta["guest_identities"][side]
        for name in (side, f"repeat-{side}-2", f"repeat-{side}-3"):
            record = runs[name]
            log = gzip.decompress((ROOT / f"{name}.log.gz").read_bytes())
            actual = hashlib.sha256(log).hexdigest()
            require(record["kernel_sha256"] == original["build/arch/x86/boot/bzImage"] and
                    record["vmlinux_sha256"] == original["build/vmlinux"] and
                    record["initrd_sha256"] == original["initramfs.cpio"] and
                    record["log_sha256"] == actual and (side != name or original[side+".log"] == actual),
                    f"changed guest identity: {name}")
            require(all(marker in log for marker in (
                b"FOUNDRY: userspace pid=1 PASS", b"reboot: Restarting system",
                b"FOUNDRY: int_pow=65536 int_sqrt=65536 num_digits=65536 upstream_vectors=30 PASS")),
                f"missing {name} marker")
    print("Six archived boot logs match the two kernel identities.")
    for stem, count in (("crc16", 16908288), ("crc7", 131328)):
        folder = Path("folds") / stem
        result = load(folder / "direct.json")
        manifest = load(folder / "direct-manifest.json")
        hashes = result["sha256"]
        require(hashes[str(folder / "rust/borrowed.json")] == digest(ROOT / folder / "direct-manifest.json") and
                hashes[str(folder / "rust/borrowed.rs")] == digest(ROOT / folder / "rust/borrowed.rs") and
                hashes[str(folder / "rust/borrowed.o")] == manifest["object_sha256"] and
                result["matches"] == count and result["split_stream_checks"] == 65536 and
                set(result["benchmarks"]) == {"1-32 bytes", "1024-4096 bytes"}, f"{stem} evidence")
        for sample in result["benchmarks"].values():
            require(ratios_for(sample["pairs_ns"])[14] == sample["upper"] <= 1, f"{stem} timing")
        print(f"{stem}: {count} matches; two direct-call time gates passed")
    survey = load("survey/summary.json")
    s = survey["summary"]
    require(survey["inventory_sha256"] == meta["registry_sha256"] and
            s["source_entries"] == load("inventory.json")["files"] and
            sum(s["dispositions"].values()) == s["objects"] and
            s["preprocessed_groups"] == len(survey["preprocessed_dispositions"]), "coverage accounting")
    print("Survey:", s["dispositions"])


if __name__ == "__main__":
    check()
