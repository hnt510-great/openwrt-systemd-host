# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=bpf-headers
PKG_PATCHVER:=7.4
include $(TOPDIR)/target/linux/generic/kernel-$(PKG_PATCHVER)
PKG_VERSION:=$(PKG_PATCHVER)$(strip $(LINUX_VERSION-$(PKG_PATCHVER)))
PKG_RELEASE:=$(CONFIG_OPENWRT_KERNEL_SEQUENCE)
PKG_LICENSE:=GPL-2.0-only
PKG_SOURCE:=linux-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=@KERNEL/linux/kernel/v$(firstword $(subst ., ,$(PKG_VERSION))).x
PKG_HASH:=$(LINUX_KERNEL_HASH-$(PKG_VERSION))
PKG_FILE_DEPENDS:=$(TOPDIR)/target/linux/generic/kernel-$(PKG_PATCHVER)
PKG_CONFIG_DEPENDS:=CONFIG_NATIVE_AMD64_KERNEL CONFIG_OPENWRT_KERNEL_SEQUENCE

# Only the samples and selftest helpers are absent from the signed Kbuild tree.
# Keep the independent UAPI package and its bootstrap build directory untouched.
PKG_UNPACK = $(TAR) -C $(PKG_BUILD_DIR) -xJf $(DL_DIR)/$(PKG_SOURCE) \
	--strip-components=1 --wildcards --no-wildcards-match-slash \
	'linux-$(PKG_VERSION)/samples/bpf/*.h' \
	'linux-$(PKG_VERSION)/tools/testing/selftests/bpf/*.h'

NATIVE_DEV_DEPENDS:=NATIVE_AMD64_KERNEL:linux-headers-amd64 !NATIVE_AMD64_KERNEL:kernel-dev-headers

include $(INCLUDE_DIR)/package.mk

# Schema 3 uses Linux VERSION.PATCHLEVEL.SUBLEVEL even at the .0 release.
BPF_LINUX_VERSION:=$(PKG_VERSION)$(if $(word 3,$(subst ., ,$(PKG_VERSION))),,.0)
BPF_KERNEL_RELEASE:=$(if $(CONFIG_NATIVE_AMD64_KERNEL),$(BPF_LINUX_VERSION)-$(CONFIG_OPENWRT_KERNEL_SEQUENCE)-amd64,$(PKG_VERSION)-$(CONFIG_OPENWRT_KERNEL_SEQUENCE)-openwrt)

define Package/bpf-headers
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Linux BPF sample and selftest headers
  DEPENDS:=@TARGET_x86_64 @OPENWRT_KERNEL_UPGRADE
  EXTRA_DEPENDS:=linux-headers-$(BPF_KERNEL_RELEASE)
  HIDDEN:=1
endef

define Build/Configure
endef

define Build/Compile
	$(NATIVE_PKG_RUN) --script 'set -eu; \
		tree=/usr/src/linux-headers-$(BPF_KERNEL_RELEASE); \
		grep -Fx "$(BPF_KERNEL_RELEASE)" "$$$$tree/include/config/kernel.release" > kernel.release; \
		test -s "$$$$tree/include/generated/autoconf.h"'
endef

define Package/bpf-headers/install
	$(INSTALL_DIR) $(1)/usr/share/bpf-headers/bpf
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/kernel.release $(PKG_BUILD_DIR)/samples/bpf/*.h $(1)/usr/share/bpf-headers/
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/tools/testing/selftests/bpf/*.h $(1)/usr/share/bpf-headers/bpf/
endef

$(eval $(call BuildPackage,bpf-headers))
