
## 2026-12-22 · Automatic sweep try, restart rule, sweep-cause findings (staged, not deployed)
- Cause: nothing started a sweep automatically before this round. The "Automatic" setting only reviewed existing sweeps. Last sweep 2026-12-21 00:51 UTC. Refusals left no journal record. Requalify was disabled while paused.
- Live exhaustion (read-only): active build fully linked, 0 eligible, 0 reviews; 751 verified records bound to other builds, unusable here.
- Change: sweep.auto_decision + Sweep.automatic() (one try per build, lab open and idle, KVM, never over pause, attempt recorded before start). controller worker calls it; startup applies host.restart_clears (owner, lab, Unreal markers only, nothing pending).
- Tests: quick suite 11/11 PASS (incl. work, auto, auto_flow, restart). Dashboard suite PASS after control_test.py fixture fix: fixture now checks the automatic start, cancels it with the sweep ID, then tests endurance. Full offline earlier: all PASS except dashboard (fixed) and evidence (pre-existing on untouched HEAD 094dc72, fixture has no matching sweep).
- Build: out/build-auto/app (152 files, repo out/). verify.py: 59 PASS (packs older cycle/ tree only).
- Not deployed. Live service untouched. Decision pending: deploy (restart resumes lab), evidence fixture.
