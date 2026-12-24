#!/bin/sh
# Rebuilds src/tls from Blood's own `tls` package: fetches it at the commit of the v0.0.22 release,
# applies tls.patch, and moves it into the namespace `bh.tls`, since a fetched package can only hold
# namespaces of its own. Git checks the contents against the commit's hash.
#
# usage: tools/vendor-tls.sh DIRECTORY    (a new one; compare it with src/tls, then copy it there)
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$1
[ ! -e "$out" ] || { echo "$out exists" >&2; exit 1; }
commit=0d07ddcf89721ce27cff19f8a346029fc0f28937
tmp=$(mktemp -d)
git -C "$tmp" init -q
git -C "$tmp" fetch -q --depth 1 https://github.com/anomalyco/blood.git "$commit"
git -C "$tmp" checkout -q "$commit" -- pkg/tls LICENSE
rm -r "$tmp/pkg/tls/tls-audit-onboarding.md" "$tmp/pkg/tls/io"
find "$tmp/pkg/tls" -name '*_tests.blood' -exec rm {} +
patch -s -p1 -d "$tmp/pkg/tls" < "$here/tls.patch"
rm "$tmp/pkg/tls/package.blood"
cp "$tmp/LICENSE" "$tmp/pkg/tls/LICENSE"
find "$tmp/pkg/tls" -name '*.blood' -exec sed -i -E "$(cat "$here/tls-namespace.sed")" {} +
mv "$tmp/pkg/tls" "$out"
echo "left the rest of the checkout in $tmp"
