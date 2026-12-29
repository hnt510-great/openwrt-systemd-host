#
# Copyright (C) 2021 Tony Ambardar <itugrok@yahoo.com>
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=kselftests-bpf
PKG_RELEASE:=$(CONFIG_OPENWRT_KERNEL_SEQUENCE)
PKG_MAINTAINER:=Tony Ambardar <itugrok@yahoo.com>

PKG_BUILD_FLAGS:=no-lto
PKG_BUILD_PARALLEL:=1
PKG_FLAGS:=nonshared

NATIVE_DEV_DEPENDS:=elfutils-dev libpcap-dev zlib-dev
NATIVE_TOOL_DEPENDS:=clang llvm-tools lld pahole bpftool-minimal xz gzip zstd file
LINUX_TOOLS_FILES:=Makefile arch/x86 include scripts tools
LINUX_TOOLS_NEED_HEADERS:=1
include $(TOPDIR)/package/devel/linux-tools.mk

include $(INCLUDE_DIR)/package.mk

define Package/kselftests-bpf
  SECTION:=devel
  CATEGORY:=Development
  DEPENDS:= \
	+libelf +zlib +libpthread +librt +libpcap @!IN_SDK \
	@KERNEL_DEBUG_FS @KERNEL_DEBUG_INFO_BTF @KERNEL_BPF_EVENTS
  EXTRA_DEPENDS:=linux-image-$(LINUX_TOOLS_RELEASE)
  TITLE:=Linux Kernel Selftests (BPF)
  URL:=https://www.kernel.org
endef

define Package/kselftests-bpf/description
  kselftests-bpf is the Linux kernel BPF test suite
endef

SELFTEST_DIR:=tools/testing/selftests/bpf

# The verified manifest identifies the kernel asset and checks its digest.
# Schema 3 stores bzImage, schema 2 retains vmlinux alongside linux.config.
define Build/Configure
	set -eu; \
	config="$$$$(python3 "$(SCRIPT_DIR)/native-kernel-track.py" --manifest "$(NATIVE_KERNEL_MANIFEST)" --print-linux-config)"; \
	grep -qx CONFIG_DEBUG_INFO_BTF=y "$$$$config"; \
	cp "$$$$config" "$(PKG_BUILD_DIR)/linux.config"; \
	cp "$$$$(dirname "$$$$config")/$(if $(CONFIG_NATIVE_AMD64_KERNEL),bzImage,vmlinux)" "$(PKG_BUILD_DIR)/"
	$(NATIVE_PKG_RUN) --script 'set -eu; \
		grep -Fx "$(LINUX_TOOLS_RELEASE)" $(LINUX_TOOLS_HEADERS)/include/config/kernel.release; \
		cmp $(LINUX_TOOLS_HEADERS)/.config linux.config; \
		rm -rf kbuild; cp -a $(LINUX_TOOLS_HEADERS) kbuild; \
		$(if $(CONFIG_NATIVE_AMD64_KERNEL),scripts/extract-vmlinux bzImage > kbuild/vmlinux,cp vmlinux kbuild/vmlinux); \
		/usr/libexec/bpftool-minimal btf dump file kbuild/vmlinux format raw > /dev/null'
endef

# Let the selftests Makefile build its matching resolve_btfids and pass it
# through to Kbuild. The signed headers stay on the read-only overlay.
define Build/Compile
	$(call Build/Compile/Default,-C $(SELFTEST_DIR) VMLINUX_BTF=/work/src/kbuild/vmlinux \
		KDIR=/work/src/kbuild BPFTOOL=/usr/libexec/bpftool-minimal test_verifier bpf_testmod.ko)
endef

define Package/kselftests-bpf/install
	$(INSTALL_DIR) $(1)/usr/libexec/$(PKG_NAME)
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/$(SELFTEST_DIR)/test_verifier $(1)/usr/libexec/$(PKG_NAME)/
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/$(SELFTEST_DIR)/bpf_testmod.ko $(1)/usr/libexec/$(PKG_NAME)/
endef

$(eval $(call BuildPackage,kselftests-bpf))
