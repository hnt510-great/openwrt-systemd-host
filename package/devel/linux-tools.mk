# SPDX-License-Identifier: GPL-2.0-only
# The same release as target/linux/x86/64, in the consuming recipe's own
# directory. Never run a userspace make in a prepared kernel tree.
LINUX_TOOLS_SERIES:=7.4
LINUX_TOOLS_INPUT:=$(TOPDIR)/target/linux/generic/kernel-$(LINUX_TOOLS_SERIES)
include $(LINUX_TOOLS_INPUT)
PKG_FILE_DEPENDS += $(TOPDIR)/package/devel/linux-tools.mk $(LINUX_TOOLS_INPUT)
LINUX_TOOLS_VERSION:=$(LINUX_TOOLS_SERIES)$(strip $(LINUX_VERSION-$(LINUX_TOOLS_SERIES)))

ifneq ($(strip $(LINUX_TOOLS_FILES)),)
  PKG_VERSION:=$(LINUX_TOOLS_VERSION)
  PKG_SOURCE:=linux-$(PKG_VERSION).tar.xz
  PKG_SOURCE_URL:=@KERNEL/linux/kernel/v$(firstword $(subst ., ,$(PKG_VERSION))).x
  PKG_HASH:=$(LINUX_KERNEL_HASH-$(PKG_VERSION))
  PKG_UNPACK = $(TAR) -C $(PKG_BUILD_DIR) -xJf $(DL_DIR)/$(PKG_SOURCE) \
	--strip-components=1 $(addprefix linux-$(PKG_VERSION)/,$(LINUX_TOOLS_FILES))
endif

# Use the signed prepared tree only for interfaces absent from upstream UAPI.
ifneq ($(LINUX_TOOLS_NEED_HEADERS),)
  PKG_CONFIG_DEPENDS += CONFIG_OPENWRT_KERNEL_SEQUENCE CONFIG_NATIVE_AMD64_KERNEL
  NATIVE_DEV_DEPENDS += NATIVE_AMD64_KERNEL:linux-headers-amd64 !NATIVE_AMD64_KERNEL:kernel-dev-headers
  LINUX_TOOLS_AMD64:=$(LINUX_TOOLS_VERSION)$(if $(word 3,$(subst ., ,$(LINUX_TOOLS_VERSION))),,.0)
  LINUX_TOOLS_RELEASE:=$(if $(CONFIG_NATIVE_AMD64_KERNEL),$(LINUX_TOOLS_AMD64)-$(CONFIG_OPENWRT_KERNEL_SEQUENCE)-amd64,$(LINUX_TOOLS_VERSION)-$(CONFIG_OPENWRT_KERNEL_SEQUENCE)-openwrt)
  LINUX_TOOLS_HEADERS:=/usr/src/linux-headers-$(LINUX_TOOLS_RELEASE)
endif
