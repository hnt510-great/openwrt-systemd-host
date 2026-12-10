#!/bin/sh
# Run as root in a disposable router-dev guest.
set -eu
release=$(uname -r)
test "$release" = "${1:?supply the kernel release from kernel-manifest.json}"
grep -F 'native-m2' /proc/version
kernelctl check
test -s /sys/kernel/btf/vmlinux
work=$(mktemp -d)
module=native_kbuild_probe
trap 'if [ -d "/sys/module/$module" ]; then rmmod "$module"; fi; rm -rf "$work"' EXIT
cat > "$work/$module.c" <<'SRC'
#include <linux/init.h>
#include <linux/module.h>

static int __init probe_init(void) { return 0; }
static void __exit probe_exit(void) {}
module_init(probe_init);
module_exit(probe_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Native kernel headers smoke test");
SRC
printf 'obj-m := %s.o\n' "$module" > "$work/Makefile"
headers="/lib/modules/$release/build"
make -C "$headers" M="$work" modules
"$headers/tools/objtool/objtool" --stackval "$work/$module.o"
insmod "$work/$module.ko"
test -d "/sys/module/$module"
rmmod "$module"
