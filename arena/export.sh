#!/bin/sh
# Assembles the two HttpArena entries, each a package that fetches this library at a commit.
#
# usage: arena/export.sh COMMIT DIRECTORY [REPOSITORY]
#
# Then copy DIRECTORY/blood-http and DIRECTORY/blood-http-tuned to frameworks/ in a fork of HttpArena and
# run ./scripts/validate.sh on each. COMMIT is a full hash that REPOSITORY has. To try a local clone, give
# its file:// URL and set BLOOD_PKG_ALLOW_LOCAL=1.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
commit=$1
out=$2
repo=${3:-https://github.com/Vivalldi/blood-http.git}
for pair in blood-http:standard blood-http-tuned:tuned; do
    name=${pair%%:*}
    main=${pair#*:}
    d=$out/$name
    mkdir -p "$out"
    mkdir "$d" "$d/src"
    cp "$here/entries/$name/meta.json" "$here/entries/$name/README.md" "$d/"
    cp "$here/src/shared.blood" "$here/src/$main.blood" "$d/src/"
    sed -e "s/@TITLE@/$name: see README.md./" -e "s/@MAIN@/arena.$main.main/" "$here/entries/Dockerfile" > "$d/Dockerfile"
    cat > "$d/package.blood" <<P
Package {
    name: "arena"
    src: "src"
    toolchain: "0.0.22"
    deps: [
        Dep {
            name: "bh"
            source: .Git { url: "$repo", rev: "$commit" }
            caps: [.Clock, .Env, .Fs, .Net, .Process, .Random, .Scheduler]
            allow_ffi: true
        }
        Dep { name: "http", source: .Blood, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
    ]
    grants: [
        Grant { via: ["http", "schedule"], caps: [.Clock] }
        Grant { via: ["http", "tls"], caps: [.Fs] }
        Grant { via: ["http", "tls.io"], caps: [.Fs, .Net] }
    ]
}
P
    (cd "$d" && blood pkg lock)
done
