include $(TOPDIR)/rules.mk

include $(INCLUDE_DIR)/kernel.mk

PKG_NAME:=kernel-dev-headers
PKG_VERSION:=$(LINUX_VERSION)
PKG_RELEASE:=$(LINUX_RELEASE)

PKG_LICENSE:=GPL-2.0-only
PKG_LICENSE_FILES:=COPYING
PKG_FILE_DEPENDS:=$(SCRIPT_DIR)/kernel-package.py $(SCRIPT_DIR)/merge-usr.py

include $(INCLUDE_DIR)/package.mk

ifeq ($(DUMP),)
  KERNEL_DEV_BUILD_ID:=$(shell cat $(LINUX_DIR)/.vermagic \
	$(LINUX_DIR)/Module.symvers 2>/dev/null | $(MKHASH) md5)
  STAMP_BUILT:=$(STAMP_BUILT)_$(KERNEL_DEV_BUILD_ID)$(if $(KBUILD_INPUT_KEY),_$(KBUILD_INPUT_KEY))
endif

# Keep this aligned with the prepared kernel tree exported by target/sdk.
KERNEL_DEV_ARCH_FILES:= \
	Makefile* \
	module.lds \
	Kbuild.platforms \
	*/Platform \
	include \
	*/include \
	scripts \
	kernel/asm-offsets.s \
	kernel/module.lds

KERNEL_DEV_BASE_FILES:= \
	.config \
	Makefile \
	scripts \
	tools/objtool \
	include \
	Module.symvers \
	modules.builtin \
	$(addprefix arch/$(LINUX_KARCH)/,$(KERNEL_DEV_ARCH_FILES))

KERNEL_DEV_FILES:=$(patsubst $(LINUX_DIR)/%,%,$(wildcard $(addprefix $(LINUX_DIR)/,$(KERNEL_DEV_BASE_FILES))))
KERNEL_HEADERS_DIR:=linux-headers-$(LINUX_UNAME_VERSION)
KERNEL_DEV_VERSION:=$(subst -rc,_rc,$(LINUX_VERSION))~$(LINUX_VERMAGIC)-r$(LINUX_RELEASE)

define Package/kernel-dev-headers
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Prepared Linux kernel headers for native module builds
  VERSION:=$(if $(CONFIG_OPENWRT_KERNEL_UPGRADE),1000.$(CONFIG_OPENWRT_KERNEL_SEQUENCE).)$(KERNEL_DEV_VERSION)
  # With kernel packages this is the Debian-style linux-headers metapackage:
  # the tree itself ships in linux-headers-<release>.
  EXTRA_DEPENDS:=$(if $(CONFIG_OPENWRT_KERNEL_UPGRADE),linux-headers-$(KERNEL_GENERATION) (=$(KERNEL_PACKAGE_VERSION)),kernel (=$(KERNEL_DEV_VERSION)))
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC @(!EXTERNAL_TOOLCHAIN||NATIVE_TOOLCHAIN) \
	+gcc +make +binutils
  PKGARCH:=x86_64
endef

define Package/kernel-dev-headers/description
  Installs the configured kernel headers, generated headers, Kbuild scripts,
  Module.symvers, and native helper programs required to build external kernel
  modules on this x86_64 target. It also provides conventional Linux header
  paths used by distro-oriented build systems.
endef

ifeq ($(CONFIG_OPENWRT_KERNEL_UPGRADE),y)
KERNEL_DEV_PYTHON:=$(if $(wildcard $(STAGING_DIR_HOST)/bin/python3),$(STAGING_DIR_HOST)/bin/python3,python3)

define Build/Compile
	rm -rf $(PKG_BUILD_DIR)/header-payload
	$(call InstallKernelHeaders,$(PKG_BUILD_DIR)/header-payload)
	$(RSTRIP) $(PKG_BUILD_DIR)/header-payload
	$(KERNEL_DEV_PYTHON) $(SCRIPT_DIR)/merge-usr.py \
		$(PKG_BUILD_DIR)/header-payload --package kernel-dev-headers
	$(KERNEL_DEV_PYTHON) $(SCRIPT_DIR)/kernel-package.py \
		--root $(PKG_BUILD_DIR)/header-payload --name kernel-dev-headers \
		--release $(KERNEL_GENERATION) --stage $(KERNEL_BUILD_DIR)/kernel-bundle/$(KERNEL_GENERATION) \
		--linux $(LINUX_DIR)
endef
else
define Build/Compile
endef
endif

define InstallKernelHeaders
	$(INSTALL_DIR) $(1)/usr/src/$(KERNEL_HEADERS_DIR)
	$(TAR) -cf - -C $(LINUX_DIR) $(KERNEL_DEV_FILES) | \
		$(TAR) -xf - -C $(1)/usr/src/$(KERNEL_HEADERS_DIR)
	# The SDK file set intentionally omits foreign architecture DTS trees.
	find $(1)/usr/src/$(KERNEL_HEADERS_DIR)/scripts/dtc/include-prefixes \
		-type l -delete
	# The prepared module-build tree omits the kernel documentation tools.
	find $(1)/usr/src/$(KERNEL_HEADERS_DIR)/scripts -maxdepth 1 \
		-name kernel-doc -xtype l -delete
	# External builds use the generated headers and executable helpers.
	find $(1)/usr/src/$(KERNEL_HEADERS_DIR) -type f \
		\( -name '*.o' -o -name '*.a' -o -name '.*.cmd' -o -name '.*.d' \) -delete

	$(INSTALL_DIR) $(1)/lib/modules/$(LINUX_UNAME_VERSION)
	$(LN) ../../../usr/src/$(KERNEL_HEADERS_DIR) \
		$(1)/lib/modules/$(LINUX_UNAME_VERSION)/build
	$(LN) ../../../usr/src/$(KERNEL_HEADERS_DIR) \
		$(1)/lib/modules/$(LINUX_UNAME_VERSION)/source
endef

define Package/kernel-dev-headers/install
	$(if $(CONFIG_OPENWRT_KERNEL_UPGRADE),,$(call InstallKernelHeaders,$(1)))
	$(INSTALL_DIR) $(1)/usr/src
	$(LN) $(KERNEL_HEADERS_DIR) $(1)/usr/src/linux
	# Debian-style multiarch header locations without duplicating the headers.
	$(INSTALL_DIR) \
		$(1)/usr/include/x86_64-linux-gnu \
		$(1)/usr/include/x86_64-openwrt-linux-gnu
	for header in a.out.h asm bits fpu_control.h gnu ieee754.h sys; do \
		$(LN) ../$$$$header $(1)/usr/include/x86_64-linux-gnu/$$$$header; \
		$(LN) ../$$$$header $(1)/usr/include/x86_64-openwrt-linux-gnu/$$$$header; \
	done
endef

$(eval $(call BuildPackage,kernel-dev-headers))
