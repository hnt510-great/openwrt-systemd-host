#!/bin/sh
# Refresh the Gitea mirror as the developer. Jenkins never receives the SSH key.
set -eu
umask 027
root=/srv/openwrt-ci
candidate=${1:?Usage: scripts/submit-candidate.sh /path/to/frozen-bundle}
name=$(basename "$(realpath "$candidate")")
case "$name" in ''|.*|*[!a-zA-Z0-9_.-]*) echo "Use a simple candidate name" >&2; exit 1;; esac
git -C "$root/openwrt.git" fetch --no-tags origin +refs/heads/openwrt_native_build:refs/heads/openwrt_native_build
revision=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["git_commit"])' "$candidate/manifest.json")
git -C "$root/openwrt.git" merge-base --is-ancestor "$revision" openwrt_native_build || {
    echo 'Push the candidate commit to Gitea first' >&2
    exit 1
}
dest=$root/incoming/$name
if [ "$(realpath "$candidate")" != "$dest" ]; then
    mkdir "$dest"
    cp -R --reflink=auto "$candidate/." "$dest/"
fi
chmod -R g+rX "$dest"
echo "http://127.0.0.1:8080/job/openwrt-release/build?delay=0sec  CANDIDATE=$name"
