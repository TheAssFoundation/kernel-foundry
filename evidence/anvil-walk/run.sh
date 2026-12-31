#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# One function, start to finish. Needs clang, lld and llvm tools of the version the corpus was built with, on PATH.
#   WALK_KEY='arch/x86/kernel/fpu/signal.c::copy_fpstate_to_sigframe' WALK_CORPUS=out/anvil/corpus/lab WALK_OBJ=out/anvil/objcache WALK_OUT=/tmp/walk/one sh evidence/anvil-walk/run.sh
set -e
mkdir -p "$WALK_OUT"; WALK_CORPUS=$(realpath "$WALK_CORPUS"); WALK_OBJ=$(realpath "$WALK_OBJ"); WALK_OUT=$(realpath "$WALK_OUT"); export WALK_KEY WALK_CORPUS WALK_OBJ WALK_OUT
cd "$(dirname "$0")"; : "${PYTHON:=python3}"
echo '== Anvil as it is';            $PYTHON -B now.py
echo '== walking the C';             $PYTHON -B push.py
echo '== the report';                $PYTHON -B report.py > "$WALK_OUT/report.txt"; head -c 6000 "$WALK_OUT/report.txt"
echo '== the report fed to Anvil';   $PYTHON -B feed.py
echo '== places the test runs';      $PYTHON -B cover.py
