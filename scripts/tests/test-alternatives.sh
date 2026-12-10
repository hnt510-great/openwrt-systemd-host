#!/bin/sh
set -eu
test_root=$(mktemp -d)
trap 'rm -rf "$test_root"' EXIT HUP INT TERM
mkdir -p "$test_root/usr/bin" "$test_root/usr/lib/apk/packages"
ln -s usr/lib "$test_root/lib"
touch "$test_root/usr/bin/busybox" "$test_root/usr/bin/openwrt-test-mount"
echo '100:/usr/bin/mount:/usr/bin/busybox' > "$test_root/lib/apk/packages/busybox.alternatives"
echo '200:/usr/bin/mount:/usr/bin/openwrt-test-mount' > "$test_root/lib/apk/packages/test.alternatives"
IPKG_INSTROOT="$test_root"
export IPKG_INSTROOT
. "$(dirname "$0")/../../package/base-files/files/lib/functions.sh"
update_alternatives install test
update_alternatives install busybox
[ "$(readlink "$test_root/usr/bin/mount")" = /usr/bin/openwrt-test-mount ]
update_alternatives remove test
[ "$(readlink "$test_root/usr/bin/mount")" = /usr/bin/busybox ]
update_alternatives install test
[ "$(readlink "$test_root/usr/bin/mount")" = /usr/bin/openwrt-test-mount ]
rm "$test_root/usr/bin/openwrt-test-mount"
update_alternatives install busybox
[ "$(readlink "$test_root/usr/bin/mount")" = /usr/bin/busybox ]
echo 'alternative install, removal, reinstall and missing payload checks passed'

# A BusyBox upgrade can leave a sort applet that ignores per-key flags.
hook_root="$test_root/hook"
metadata="$hook_root/usr/lib/apk/packages"
tools="$hook_root/tools"
mkdir -p "$metadata" "$tools" "$hook_root/usr/sbin"
sbin="$hook_root/usr/sbin"
touch "$sbin/kmod" "$sbin/kmodloader" "$sbin/ubox"
cat > "$metadata/providers.alternatives" <<EOF
100:$sbin/modprobe:$sbin/kmodloader
200:$sbin/modprobe:$sbin/kmod
300:$sbin/modprobe:$sbin/missing
200:$sbin/modprobe:$sbin/ubox
100:$sbin/modinfo:$sbin/kmodloader
EOF
sort_path=$(command -v sort)
printf '#!/bin/sh\nexec "%s"\n' "$sort_path" > "$tools/sort"
chmod +x "$tools/sort"
hook="$(dirname "$0")/../../package/utils/busybox/files/10-alternatives.hook"
sed -e "s|/lib/apk/packages|$metadata|g" \
	-e "s|/usr/bin/busybox|$hook_root/usr/bin/busybox|g" "$hook" > "$hook_root/hook.sh"
IPKG_INSTROOT= PATH="$tools:$PATH" LC_ALL=C sh "$hook_root/hook.sh" post-commit
[ "$(readlink "$sbin/modprobe")" = "$sbin/kmod" ]
[ "$(readlink "$sbin/modinfo")" = "$sbin/kmodloader" ]
echo 'post-commit alternatives select the highest available priority with BusyBox sort semantics'
