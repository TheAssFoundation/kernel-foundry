#!/usr/bin/env bash
# A-SF1: Smatch with the owner's patch (smatch-facts.patch, GPL-2.0-or-later like Smatch), the facts pass over the lab
# kernel, in RAM, on a copy; the stock pass-2 database gives the ranges. Smatch is run as a separate tool.
# Written with AI assistance (Claude).
set -euo pipefail
root=/home/gamer/Documents/kernel-foundry; out=/scratch/smatch/out; patch=$root/evidence/anvil-smatch/smatch-facts.patch
work=$(mktemp -d /tmp/kf-smatch.XXXXXX); trap 'rm -rf -- "$work"' EXIT
[[ $(findmnt -T "$work" -n -o FSTYPE) == tmpfs ]]
export PERL5LIB=$(find /scratch/smatch/perl -type d -name vendor_perl | paste -sd:)
git clone -q https://github.com/error27/smatch "$work/smatch-facts"; cd "$work/smatch-facts"; git checkout -q 5189e3f
test "$(git rev-parse --short=7 HEAD)" = 5189e3f
git apply --check "$patch"; git apply "$patch"; git diff --stat | tail -1
make -s -j"${ASSCODE_JOBS:-8}" HAVE_LLVM=no >"$out/smatch-facts-build.log" 2>&1 || { tail -20 "$out/smatch-facts-build.log"; exit 2; }
SM=$work/smatch-facts
(cd validation && ./test-suite single sm_facts.c) 2>&1 | tail -3
tar=$root/out/anvil/cache/linux-7.3.8.tar.xz
echo "92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec  $tar" | sha256sum -c --quiet -
xz -dc -T4 "$tar" | tar xf - -C "$work" --no-same-owner
src=$work/linux-7.3.8; B=$work/build; D=$work/claims; mkdir "$B" "$D"; cp "$root/out/anvil/corpus/lab/config" "$B/.config"
k() { env -i PATH=/usr/bin LANG=C HOME="$work" TMPDIR="$work" PERL5LIB="$PERL5LIB" KBUILD_BUILD_USER=anvil KBUILD_BUILD_HOST=anvil make -C "$src" ARCH=x86_64 LLVM=1 O="$B" "$@"; }
k -s olddefconfig
cp "$out/smatch_db.pass2.sqlite" "$B/smatch_db.sqlite"; before=$(sha256sum < "$B/smatch_db.sqlite")
t=$SECONDS
k -j"${ASSCODE_JOBS:-8}" -k C=2 CHECK="$SM/smatch -p=kernel --file-output --succeed --call-tree --info --spammy --facts --facts-headers=$D --data=$SM/smatch_data" vmlinux >"$out/facts-pass.log" 2>&1 || echo "make ended with status $? (-k keeps going)"
echo "facts pass: CHECK lines $(grep -c '^  CHECK ' "$out/facts-pass.log"), .smatch.facts files in source $(find "$src" -name '*.smatch.facts' | wc -l), in build $(find "$B" -name '*.smatch.facts' | wc -l), header claims $(ls "$D" | wc -l), $((SECONDS-t)) s"
test "$before" = "$(sha256sum < "$B/smatch_db.sqlite")" && echo "smatch_db.sqlite: not written"
cd "$work"; rm -f "$out/smatch_facts.sqlite"
"$SM/smatch_data/db/facts_db.py" build . --db "$out/smatch_facts.sqlite" --strip "$src/" | tee "$out/facts-build.txt"
"$SM/smatch_data/db/facts_db.py" stats --db "$out/smatch_facts.sqlite" | tee "$out/facts-stats.txt"
sqlite3 "$out/smatch_facts.sqlite" "select 'files not under the source', count(distinct file) from facts where file like '/%' or file like '../%' or file like 'build/%'; select file from facts where file like '/%' or file like 'build/%' or file like '../%' limit 3;"
for q in "inputs ___ratelimit" "returns folio_referenced" "returns copy_from_kernel_nofault"; do echo "== $q"; "$SM/smatch_data/db/facts_db.py" $q --db "$out/smatch_facts.sqlite" | head -30; done
cp "$SM/smatch_data/db/facts_db.py" "$SM/Documentation/facts.rst" "$out/"; ls -la "$out/smatch_facts.sqlite"
