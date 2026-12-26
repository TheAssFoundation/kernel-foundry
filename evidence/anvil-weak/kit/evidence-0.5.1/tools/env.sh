# Workspace environment for running Anvil 0.5.1 outside the lab (no systemd scope here).
export ANVIL_OUT=/home/claude/anvil-051/out
export PYTHONPATH=/home/claude/anvil-lab/shim
export PYTHONDONTWRITEBYTECODE=1
export ANVIL_SCRATCH=/home/claude/anvil-051/scratch
export TMPDIR=/home/claude/anvil-051/scratch
# clang 20 first on PATH: Anvil 0.5.1's worlds need __typeof_unqual__ (clang 19 or later). The corpus itself was built with clang 18.
export PATH=/home/claude/anvil-051/bin20:$PATH
