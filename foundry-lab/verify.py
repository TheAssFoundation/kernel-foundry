"""Check a fresh public build. No access to the operator's machine is required."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
def check(ok, detail):
    if not ok:
        raise SystemExit("FAILED " + detail)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    coverage = json.loads((ROOT/'ForgeLab/proof/coverage.json').read_bytes())
    check(coverage["config"] == sha(ROOT/"cycle/pilot/base.config"), "original configuration")
    check(sum(coverage['archives'].values()) == coverage['members'] == 1169, "census")
    check(coverage['rust'] == ['int_pow', 'int_sqrt', 'num_digits']
          and coverage['archives']['C'] == 1137 and not coverage["complete"]
          and coverage["promotion"] == "HOLD", "scope or promotion")
    tractor = ROOT/'research/tractor'
    for line in (tractor/'SHA256SUMS').read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        check(Path(name).name == name and sha(tractor/name) == digest, name)
    subprocess.run([sys.executable, '-B', 'cycle/pack.py'], cwd=ROOT, check=True)
    archive = ROOT/'Foundry-Cycle.zip'
    with zipfile.ZipFile(archive) as z:
        check(z.testzip() is None, "installer ZIP integrity")
        variants = json.loads(z.read("manifest.json"))
        check(len(variants) == 32, "upgrade paths")
        for label in ("before-original", "before-staged", "after-original", "after-staged"):
            a, b = variants[label], variants[label+"-cycle1"]
            check(a["same"] == b["same"], "unchanged pins " + label)
            delta = {k for k in a["new"] if a["new"][k] != b["new"].get(k)}
            check(delta == {"src/cycle-origin.json"} and a["new"].keys() == b["new"].keys(),
                  "rollback origin " + label)
            for suffix in ("", "-cycle1", "-cycle11", "-cycle11-v1", "-cycle12", "-cycle12-v1",
                           "-cycle12-v11", "-cycle12-v11-v1"):
                prev = variants[label+suffix]
                check(prev["same"] == a["same"] and set(prev["new"]) == set(a["new"]),
                      "upgrade " + label + suffix)
                delta = {k for k in a["new"] if a["new"][k] != prev["new"][k]}
                check(delta == ({"src/cycle-origin.json"} if suffix else set()), "selection " + label + suffix)
                for part in ("base", "new"):
                    for path, digest in prev[part].items():
                        check(hashlib.sha256(z.read("files/"+digest)).hexdigest() == digest, part+" "+path)
        check(len({v["new"]["src/cycle-origin.json"] for v in variants.values()}) == 8,
              "unambiguous rollback history")
    stage = ROOT/'cycle/stage/after/staged'
    snapshot = ROOT/'current'
    files = [p for p in snapshot.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    check(len(files) == 14, "review snapshot size")
    for p in files:
        rel = p.relative_to(snapshot)
        ref = (ROOT/'lab-maint/after' if p.name in ('kft738_exchange.py','turn_worker.py') else stage) / rel
        check(p.read_bytes() == ref.read_bytes(), 'snapshot ' + str(rel))
    print("Public snapshot, pilot baseline and benchmark inventory match.")
    print(sha(archive), archive.name)
    print("Promotion HOLD. No native build or qualification was run.")

if __name__ == '__main__':
    main()
