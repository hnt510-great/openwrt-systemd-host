# SPDX-License-Identifier: GPL-2.0-only
# The compiler runs in the native sandbox. Only the output object is BPF.
BPF_DEPENDS := @HAS_BPF_TOOLCHAIN
BPF_TOOL_DEPENDS := clang llvm-tools
BPF_DEV_DEPENDS := bpf-headers libbpf-dev
BPF_TARGET := bpf$(if $(CONFIG_BIG_ENDIAN),eb,el)

# Use the generated x86 headers from the exact signed kernel generation.
# libbpf-dev supplies bpf_helpers.h and bpf_helper_defs.h under /usr/include.
BPF_KERNEL_INCLUDE = \
	-nostdinc -isystem "$$$$(clang -print-resource-dir)/include" \
	-I$$$$tree/arch/x86/include -I$$$$tree/arch/x86/include/generated \
	-I$$$$tree/include -I$$$$tree/arch/x86/include/uapi \
	-I$$$$tree/arch/x86/include/generated/uapi \
	-I$$$$tree/include/uapi -I$$$$tree/include/generated/uapi \
	-I/usr/include -I/usr/share/bpf-headers -I/work/src \
	-include linux/kconfig.h -include asm_goto_workaround.h

# Compile Linux inline functions for the native architecture before lowering
# the optimized IR to BPF. $(1) is relative to /work/src, $(3) overrides opt.
define CompileBPF
	$(NATIVE_PKG_RUN) --script 'set -eu; \
		tree=/usr/src/linux-headers-$$$$(cat /usr/share/bpf-headers/kernel.release); \
		clang -g -O2 -emit-llvm -Xclang -disable-llvm-passes \
			$(BPF_KERNEL_INCLUDE) -D__KERNEL__ -D__BPF_TRACING__ -D__TARGET_ARCH_x86 \
			-fno-stack-protector -fno-asynchronous-unwind-tables \
			-Wno-address-of-packed-member -Wno-compare-distinct-pointer-types \
			-Wno-gnu-variable-sized-type-not-at-end -Wno-pointer-sign \
			$(2) -c $(1) -o $(1:.c=.bc); \
		opt $(or $(3),-O2) -mtriple=$(BPF_TARGET) $(1:.c=.bc) -o $(1:.c=.opt); \
		llc -march=$(BPF_TARGET) -mcpu=v3 -filetype=obj $(1:.c=.opt) -o $(1:.c=.debug.o); \
		llvm-strip --strip-debug -o $(1:.c=.o) $(1:.c=.debug.o)'
endef
