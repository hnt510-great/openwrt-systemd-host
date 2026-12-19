#!/bin/sh
# Refresh the Gitea mirror as the developer. Jenkins never receives the SSH key.
set -eu
umask 027
root=/srv/openwrt-ci
usage() {
    echo "Usage: scripts/submit-candidate.sh /path/to/frozen-bundle [--plan FILE | --all]" >&2
    exit 1
}
[ "$#" -gt 0 ] || usage
candidate=$1
shift
plan=
case "${1-}" in
    --plan) [ "$#" -eq 2 ] && [ -f "$2" ] || usage; plan=$2 ;;
    --all) [ "$#" -eq 1 ] || usage ;;
    *) [ "$#" -eq 0 ] || usage ;;
esac
name=$(basename "$(realpath "$candidate")")
case "$name" in ''|.*|*[!a-zA-Z0-9_.-]*) echo "Use a simple candidate name" >&2; exit 1;; esac
dest=$root/incoming/$name
sidecar=$dest.vm-test-plan.json
if [ -n "$plan" ]; then
    tmp=$(mktemp "$root/incoming/.vm-plan.XXXXXXXX")
    trap 'rm -f "$tmp"' EXIT
    cat -- "$plan" > "$tmp"
    python3 -B "$(dirname "$0")/tests/run-host-tests.py" --gate vm --frozen "$candidate" --plan "$tmp" --list
    chmod 640 "$tmp"
fi
revision=$(python3 -c 'import json, re, sys
revision = json.load(open(sys.argv[1]))["git_commit"]
if not isinstance(revision, str) or not re.fullmatch("[0-9a-f]{40}", revision):
    sys.exit("Invalid candidate commit")
print(revision)' "$candidate/manifest.json")
git -C "$root/openwrt.git" fetch --no-tags origin refs/heads/main:refs/heads/main
git -C "$root/openwrt.git" merge-base --is-ancestor "$revision" refs/heads/main || {
    echo 'Wait for the candidate commit to land on Gitea main first' >&2
    exit 1
}
if [ "$(realpath "$candidate")" != "$dest" ]; then
    mkdir "$dest"
    cp -R --reflink=auto "$candidate/." "$dest/"
fi
chmod -R g+rX "$dest"
if [ -n "$plan" ]; then
    mv -fT "$tmp" "$sidecar"
else
    # Re-submitting the same directory without a plan must never reuse an earlier selection.
    rm -f "$sidecar"
    echo "VM selection: all"
fi
echo "http://127.0.0.1:8080/job/openwrt-release/build?delay=0sec  CANDIDATE=$name"
