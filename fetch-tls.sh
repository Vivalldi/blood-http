#!/bin/sh
# Fetches Blood's own `tls` package at the commit of the v0.0.22 release into vendor/tls and applies
# tls.patch. Git checks the contents against the commit's hash.
set -eu
cd "$(dirname "$0")"
commit=0d07ddcf89721ce27cff19f8a346029fc0f28937
rm -rf vendor
mkdir -p vendor/src
git -C vendor/src init -q
git -C vendor/src fetch -q --depth 1 https://github.com/anomalyco/blood.git "$commit"
git -C vendor/src checkout -q "$commit" -- pkg/tls LICENSE
cp -r vendor/src/pkg/tls vendor/tls
cp vendor/src/LICENSE vendor/tls/LICENSE
rm -rf vendor/src vendor/tls/tls-audit-onboarding.md vendor/tls/io vendor/tls/*_tests.blood
patch -s -p1 -d vendor/tls < tls.patch
