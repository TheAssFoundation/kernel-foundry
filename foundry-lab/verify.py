"""Check a fresh public build. No access to the operator's machine is required."""
import hashlib
import os
import shutil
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

def check_candidate(archive):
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
    with zipfile.ZipFile(archive) as z:
        check(z.testzip() is None, "installer ZIP integrity")
        variants = json.loads(z.read("manifest.json"))
        check(len(variants) == 4096, "upgrade paths")
        checked = set()
        origins = ("", "-cycle1", "-cycle11", "-cycle11-v1", "-cycle12", "-cycle12-v1",
                   "-cycle12-v11", "-cycle12-v11-v1")
        for release in ("13", "131", "132", "133", "14", "15", "16"):
            origins += tuple("-cycle"+release+s for s in origins)
        pages = []
        for label in ("before-original", "before-staged", "after-original", "after-staged"):
            a, b = variants[label], variants[label+"-cycle1"]
            check(a["same"] == b["same"], "unchanged pins " + label)
            delta = {k for k in a["new"] if a["new"][k] != b["new"].get(k)}
            check(delta == {"src/cycle-origin.json"} and a["new"].keys() == b["new"].keys(),
                  "rollback origin " + label)
            level, style = label.split("-")
            page = ROOT/"cycle/stage"/level/style/"assets/index.html"
            check(sha(page) == a["new"]["assets/index.html"], "staged dashboard " + label)
            pages.append(page)
            old=variants[label+"-cycle16"]["base"]
            def validator(src):
                code=z.read("files/"+src["src/runner.py"])
                return code[code.index(b"def diagnostics("):code.index(b"def summarize(")]
            check(validator(old)==validator(a["new"]),"qualification validator drifted")
            for suffix in origins:
                prev = variants[label+suffix]
                check(prev["same"] == a["same"] and set(prev["new"]) == set(a["new"]),
                      "upgrade " + label + suffix)
                delta = {k for k in a["new"] if a["new"][k] != prev["new"][k]}
                check(delta == ({"src/cycle-origin.json"} if suffix else set()), "selection " + label + suffix)
                if suffix.startswith("-cycle16"):
                    before,after=prev["base"],prev["new"]
                    expected={"src/cycle-origin.json","src/runner.py","src/cycle.py","src/guest_recovery.py","src/turns.py",
                              "src/reconcile.py","assets/index.html"}
                    check(after.keys()-before.keys()=={"src/fresh.py","src/quiet_boot.py"} and not before.keys()-after.keys()
                          and {k for k in before if before[k]!=after[k]}==expected,
                          "three helper reset must preserve pilot and verifier " + label + suffix)
                if suffix.startswith(("-cycle13","-cycle14","-cycle15")):
                    before, after = prev["base"], prev["new"]
                    expected = {"src/cycle.py","src/forge_build.py","src/reconcile.py","src/cycle-origin.json",
                                "src/cycle-files.json","src/cycle_pilot/recipe.sh","src/cycle_pilot/audit.py"}
                    additions = {"src/receipt_types.py","src/cycle_pilot/foundry_objcheck.rs"}
                    if not suffix.startswith("-cycle15"):
                        expected.update({"src/turn_packet.py","src/controller.py","src/retry_guard.py","assets/index.html"})
                        additions.add("src/guest_recovery.py")
                    if suffix.startswith("-cycle13"):
                        additions.update({"src/turn_evidence.py","src/AGENTS.md"})
                        if not suffix.startswith("-cycle133"):
                            expected.update({"src/cycle_pilot/build_log.py","src/cycle_pilot/corrected.rs"})
                    else:
                        expected.add("src/turn_evidence.py")
                    expected.update({"src/turns.py","src/runner.py","assets/index.html"})
                    additions.update({"src/fresh.py","src/quiet_boot.py"})
                    if suffix.startswith("-cycle15"):expected.add("src/guest_recovery.py")
                    check(after.keys()-before.keys()==additions and
                          not before.keys()-after.keys() and {k for k in before if before[k]!=after[k]}==expected,
                          "controller and pilot upgrade " + label + suffix)
                for part in ("base", "new"):
                    for path, digest in prev[part].items():
                        if digest not in checked:
                            check(hashlib.sha256(z.read("files/"+digest)).hexdigest() == digest, part+" "+path)
                            checked.add(digest)
        check(len({v["new"]["src/cycle-origin.json"] for v in variants.values()}) == 1024,
              "unambiguous rollback history")
    stage = ROOT/'cycle/stage/after/staged'
    snapshot = ROOT/'current'
    files = [p for p in snapshot.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    check(len(files) == 20, "review snapshot size")
    for p in files:
        rel = p.relative_to(snapshot)
        ref = (ROOT/'lab-maint/after' if p.name in ('kft738_exchange.py','turn_worker.py') else stage) / rel
        check(p.read_bytes() == ref.read_bytes(), 'snapshot ' + str(rel))
    print("Public snapshot, pilot baseline and benchmark inventory match.")
    # Test the staged tree and this exact candidate, even if a previous ZIP exists.
    node = shutil.which("node") or shutil.which("nodejs")
    check(node, "Node.js is needed to run dashboard regression tests before packaging.")
    subprocess.run([node, "cycle/tests/panel.js", *pages], cwd=ROOT, check=True)
    if os.environ.get("FOUNDRY_TEST_CHROMIUM"):
        subprocess.run([sys.executable, "-B", "cycle/tests/popups.py", *pages], cwd=ROOT, check=True)
    subprocess.run([sys.executable, "-B", "cycle/tests/offline.py", archive], cwd=ROOT, check=True)
    host_tools = (os.environ.get("RUSTC", "rustc"), "gcc", "nm", "objdump")
    if all(shutil.which(tool) for tool in host_tools):
        subprocess.run([sys.executable, "-B", "cycle/tests/exports.py"], cwd=ROOT, check=True)
        if shutil.which("ld"):
            subprocess.run([sys.executable, "-B", "cycle/tests/objcheck.py"], cwd=ROOT, check=True)
        else:
            print("Host ELF regression skipped because ld is absent. Builder agreement remains mandatory.")
    else:
        print("Host Rust export checks skipped because host tools are missing. Kernel checks remain mandatory.")

def main():
    subprocess.run([sys.executable, "-B", "cycle/pack.py"], cwd=ROOT, check=True)

if __name__ == '__main__':
    main()
