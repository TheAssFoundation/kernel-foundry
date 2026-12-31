#!/usr/bin/env bash
# A-SM1: the Smatch database for the lab kernel, two passes, in RAM, on a copy of source and build folder.
# Smatch: https://github.com/error27/smatch (GPL), run as a separate tool. Written with AI assistance (Claude).
set -euo pipefail
root=/home/gamer/Documents/kernel-foundry; out=/scratch/smatch/out; mkdir -p "$out" /scratch/smatch/perl /scratch/smatch/pkg
work=$(mktemp -d /tmp/kf-smatch.XXXXXX); trap 'rm -rf -- "$work"' EXIT
[[ $(findmnt -T "$work" -n -o FSTYPE) == tmpfs ]]
# Perl's DBI and DBD::SQLite are not on this system: the distribution's packages, unpacked beside (nothing installed)
if ! PERL5LIB=$(find /scratch/smatch/perl -type d -name vendor_perl | paste -sd:) perl -MDBI -MDBD::SQLite -e1 2>/dev/null; then
  cd /scratch/smatch/pkg; m=https://geo.mirror.pkgbuild.com/extra/os/x86_64
  curl -fsSL -o extra.db "$m/extra.db"
  for p in perl-dbi perl-dbd-sqlite; do
    d=$(bsdtar -tf extra.db | grep -E "^$p-[0-9][^/]*/desc$" | head -1); f=$(bsdtar -xOf extra.db "$d" | awk '/%FILENAME%/{getline;print}')
    echo "package $f"; curl -fsSL -o "$f" "$m/$f"; bsdtar -xf "$f" -C /scratch/smatch/perl usr
  done
fi
export PERL5LIB=$(find /scratch/smatch/perl -type d -name vendor_perl | paste -sd:)
perl -MDBI -MDBD::SQLite -e 'print "DBI $DBI::VERSION, DBD::SQLite $DBD::SQLite::VERSION\n"'
git clone -q https://github.com/error27/smatch "$work/smatch"; cd "$work/smatch"; git checkout -q 5189e3f
test "$(git rev-parse --short=7 HEAD)" = 5189e3f
make -s -j"${ASSCODE_JOBS:-8}" HAVE_LLVM=no >"$out/smatch-build.log" 2>&1 || { tail -20 "$out/smatch-build.log"; exit 2; }
SM=$work/smatch; ls -la "$SM/smatch" | awk '{print "smatch binary", $5, "bytes"}'
tar=$root/out/anvil/cache/linux-7.3.8.tar.xz
echo "92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec  $tar" | sha256sum -c --quiet -
xz -dc -T4 "$tar" | tar xf - -C "$work" --no-same-owner
src=$work/linux-7.3.8; B=$work/build; mkdir "$B"; cp "$root/out/anvil/corpus/lab/config" "$B/.config"
k() { env -i PATH=/usr/bin LANG=C HOME="$work" TMPDIR="$work" PERL5LIB="$PERL5LIB" KBUILD_BUILD_USER=anvil KBUILD_BUILD_HOST=anvil make -C "$src" ARCH=x86_64 LLVM=1 O="$B" "$@"; }
k -s olddefconfig
cmp "$root/out/anvil/corpus/lab/config" "$B/.config" && echo "config: the lab's, unchanged" || echo "config: differs after olddefconfig"
for pass in 1 2; do
  t=$SECONDS
  find "$src" "$B" -name "*.c.smatch*" -delete
  k -j"${ASSCODE_JOBS:-8}" -k C=2 CHECK="$SM/smatch -p=kernel --file-output --succeed --call-tree --info --spammy --data=$SM/smatch_data" vmlinux >"$out/pass$pass.log" 2>&1 || echo "make ended with status $? (pass $pass; -k keeps going)"
  echo "pass $pass: CHECK lines $(grep -c '^  CHECK ' "$out/pass$pass.log"), CC lines $(grep -c '^  CC ' "$out/pass$pass.log"), .c.smatch files $(find "$src" "$B" -name '*.c.smatch' | wc -l)"
  cd "$B"
  for e in "" .sql .caller_info; do find "$src" "$B" -name "*.c.smatch$e" -exec cat {} + > "$B/smatch_warns.txt$e"; done
  rm -f smatch_db.sqlite
  env PATH=/usr/bin PERL5LIB="$PERL5LIB" "$SM/smatch_data/db/create_db.sh" -p=kernel smatch_warns.txt >"$out/create_db$pass.log" 2>&1 || { tail -15 "$out/create_db$pass.log"; exit 4; }
  cp smatch_db.sqlite "$out/smatch_db.pass$pass.sqlite"
  sqlite3 smatch_db.sqlite "select 'caller_info rows', count(*) from caller_info; select 'return_states rows', count(*) from return_states; select 'functions with caller values (type 1001)', count(distinct function) from caller_info where type=1001;"
  echo "pass $pass took $((SECONDS-t)) s"
done
cp -r "$SM/smatch_data/db" "$out/smatch-db-scripts"; cp "$SM/LICENSE" "$out/SMATCH-LICENSE" 2>/dev/null || ls "$SM" | head -30
ls -la "$out"
