#
# Copyright (C) 2006-2010 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/kernel.mk

PKG_NAME:=kernel
PKG_FLAGS:=hold

PKG_BUILD_DIR:=$(KERNEL_BUILD_DIR)/packages
SUBTARGETS = $(sort $(filter-out feeds,$(notdir $(wildcard $(TOPDIR)/target/linux/* $(TOPDIR)/target/linux/feeds/*))))
SUBTARGET_MODULES = $(foreach t,$(SUBTARGETS),$(firstword $(wildcard $(TOPDIR)/target/linux/feeds/$(t)/modules.mk $(TOPDIR)/target/linux/$(t)/modules.mk)))
SCAN_DEPS=modules/*.mk $(TOPDIR)/target/linux/*/modules.mk $(TOPDIR)/target/linux/feeds/*/modules.mk $(TOPDIR)/target/linux/*/modules/*.mk $(TOPDIR)/target/linux/feeds/*/modules/*.mk $(TOPDIR)/include/netfilter.mk $(TOPDIR)/include/kernel-compat.mk $(TOPDIR)/configs/apk-migrations.json $(TOPDIR)/scripts/apk-migrations.py

PKG_LICENSE:=GPL-2.0-only
PKG_LICENSE_FILES:=COPYING
PKG_CPE_ID:=cpe:/o:linux:linux_kernel

export SHELL:=/bin/sh
.ONESHELL:
.SHELLFLAGS = -ec

include $(INCLUDE_DIR)/package.mk

ifeq ($(DUMP),)
  STAMP_BUILT:=$(STAMP_BUILT)_$(shell $(SCRIPT_DIR)/kconfig.pl $(LINUX_DIR)/.config | $(MKHASH) md5)
  ifeq ($(CONFIG_OPENWRT_KERNEL_UPGRADE):$(KERNEL_REUSE_DIR),y:)
    # The bundle stages these files when the virtual kernel APK is packed.
    STAMP_BUILT_DEPENDS += $(LINUX_DIR)/arch/x86/boot/bzImage $(LINUX_DIR)/System.map
  endif
  -include $(LINUX_DIR)/.config
endif

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
endef

define Build/Configure
endef

define Build/Quilt
endef

define Build/Compile
endef

define KernelPackage/depends
endef

CONFIG_PACKAGE_kernel=y
define Package/kernel
  SECTION:=sys
  CATEGORY:=Kernel
  DEFAULT:=y
  TITLE:=Virtual kernel package
  VERSION:=$(subst -rc,_rc,$(LINUX_VERSION))~$(LINUX_VERMAGIC)-r$(LINUX_RELEASE)
  URL:=https://www.kernel.org/
  PKG_FLAGS:=nonshared
endef

define Package/kernel/install
	$(INSTALL_DIR) $(1)/$(MODULES_SUBDIR)
	$(INSTALL_DATA) $(LINUX_DIR)/modules.order $(1)/$(MODULES_SUBDIR)
	$(SED) 's,.*/,,' $(1)/$(MODULES_SUBDIR)/modules.order
	$(INSTALL_DATA) $(LINUX_DIR)/modules.builtin $(1)/$(MODULES_SUBDIR)
	$(if $(CONFIG_OPENWRT_SYSTEMD),,$(SED) 's,.*/,,' $(1)/$(MODULES_SUBDIR)/modules.builtin)
	strings $(LINUX_DIR)/modules.builtin.modinfo | \
		grep -E -v "\.(file$(if CONFIG_MODULE_STRIPPED,|parmtype))=" | \
		tr '\n' '\0' > $(1)/$(MODULES_SUBDIR)/modules.builtin.modinfo
	echo $(LINUX_VERSION)~$(LINUX_VERMAGIC)-r$(LINUX_RELEASE) > $(STAGING_DIR)/kernel.version
	$(if $(CONFIG_OPENWRT_KERNEL_UPGRADE),echo $(KERNEL_PACKAGE_VERSION) > $(STAGING_DIR)/kernel-package.version)
endef

define Package/kernel/extra_provides
	sed -e 's,.*/,,' $(LINUX_DIR)/modules.builtin;
endef

$(eval $(if $(DUMP),,$(call BuildPackage,kernel)))

include $(sort $(wildcard ./modules/*.mk))
include $(INCLUDE_DIR)/kernel-compat.mk
-include $(SUBTARGET_MODULES)

ifeq ($(CONFIG_OPENWRT_KERNEL_UPGRADE),y)
# Distribution-style kernel packages: linux-image/headers-<release> and the
# linux-image-openwrt metapackage, built from the files the kmod, kernel and
# kernel-dev-headers pack hooks staged. package/Makefile runs this after all
# package compiles and before the rootfs install.
kernel-bundle: FORCE
ifneq ($(KERNEL_REUSE_DIR),)
	@test "$$(cat "$(KERNEL_REUSE_DIR)/release" 2>/dev/null)" = "$(KERNEL_GENERATION)" || { \
		echo "ERROR: KERNEL_REUSE_DIR release disagrees with $(KERNEL_GENERATION)" >&2; \
		exit 1; \
	}
	@echo "kernel-bundle: reusing verified published $(KERNEL_GENERATION) from $(KERNEL_REUSE_DIR)"
else
	python3 $(SCRIPT_DIR)/kernel-bundle.py \
		$(if $(KBUILD_NATIVE_REPO),--repo-dir "$(KBUILD_NATIVE_REPO)" --keys-dir "$(KBUILD_NATIVE_ROOT)/etc/apk/keys") \
		--stage "$(KERNEL_BUILD_DIR)/kernel-bundle/$(KERNEL_GENERATION)" \
		--config "$(TOPDIR)/.config" \
		--release "$(KERNEL_GENERATION)" \
		--version "$(KERNEL_PACKAGE_VERSION)" \
		--sequence "$(CONFIG_OPENWRT_KERNEL_SEQUENCE)" \
		--output "$(call FeedPackageDir,kernel)" \
		--apk "$(STAGING_DIR_HOST)/bin/apk" \
		--fakeroot "$(STAGING_DIR_HOST)/bin/fakeroot" \
		$(if $(CONFIG_SIGN_EACH_PACKAGE),--key "$(BUILD_KEY_APK_SEC)")
endif
endif
