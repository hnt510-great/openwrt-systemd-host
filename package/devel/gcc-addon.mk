# SPDX-License-Identifier: GPL-2.0-only
# Only the device or COBOL runtime is built here. Host GCC belongs to M2.
PKG_VERSION:=16.2.1
PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),1)
PKG_SOURCE_URL:=
gcc16_source:=$(shell python3 -B $(TOPDIR)/scripts/native-gcc16.py source)
PKG_SOURCE:=$(word 1,$(gcc16_source))
PKG_HASH:=$(word 2,$(gcc16_source))
PKG_LICENSE:=GPL-3.0-or-later WITH GCC-exception-3.1
PKG_LICENSE_FILES:=COPYING3 COPYING.RUNTIME
PKG_BUILD_PARALLEL:=1
PKG_INSTALL:=1

include $(INCLUDE_DIR)/package.mk

PKG_FILE_DEPENDS += $(TOPDIR)/package/devel/gcc-addon.mk $(TOPDIR)/toolchain/gcc/gcc16.json \
	$(TOPDIR)/scripts/native-gcc16.py $(TOPDIR)/scripts/native_build/bootstrap/gcc16.py \
	$(TOPDIR)/feeds/packages/devel/gcc/gcc16-series.json
NATIVE_BUILD_DIR:=$(PKG_BUILD_DIR)-build
NATIVE_RO_SRC:=1
GCC_TARGET:=x86_64-openwrt-linux-gnu
GCC_PRIVATE:=usr/lib/gcc/$(GCC_TARGET)/$(firstword $(subst ., ,$(PKG_VERSION)))
# The .version stamps contain ABI suffixes, not APK releases.
gcc_addon_apks=$(notdir $(wildcard $(NATIVE_REPO_DIR)/$(1)-$(PKG_VERSION)-r*.apk))
gcc_addon_pin=$(if $(filter 1,$(words $(call gcc_addon_apks,$(1)))),$(1) (=$(patsubst $(1)-%.apk,%,$(call gcc_addon_apks,$(1)))))
GCC_ADDON_PEER:=$(if $(filter cobol,$(GCC_ADDON)),gcc-cobol-frontend,gcc-plugin-$(GCC_ADDON))
GCC_ADDON_PINS:=$(call gcc_addon_pin,gcc)$(if $(call gcc_addon_pin,$(GCC_ADDON_PEER)),$(comma) $(call gcc_addon_pin,$(GCC_ADDON_PEER)))

define Package/gcc-addon
  SECTION:=devel
  CATEGORY:=Development
  URL:=https://gcc.gnu.org/
  DEPENDS:=@GCC_USE_VERSION_16 +gcc $(if $(GCC_DEVICE),+libgmp +libmpfr +libmpc)
  EXTRA_DEPENDS:=$(GCC_ADDON_PINS)
endef

define Build/Prepare
	test -n "$(call gcc_addon_pin,gcc)" && test -n "$(call gcc_addon_pin,$(GCC_ADDON_PEER))"
	python3 -B $(SCRIPT_DIR)/native-gcc16.py addon --component $(GCC_ADDON) --dl "$(DL_DIR)" --dest "$(PKG_BUILD_DIR)"
	$(Build/Patch)
endef

ifneq ($(GCC_ADDON),cobol)
NATIVE_DEV_DEPENDS:=libgmp-dev libmpfr-dev libmpc-dev libzstd-dev zlib-dev
NATIVE_TOOL_DEPENDS:=$(GCC_ADDON_TOOLS)
PKG_FILE_DEPENDS += $(TOPDIR)/package/devel/gcc-offload.sh
NATIVE_EXTRA_RO_BINDS += $(TOPDIR)/package/devel/gcc-offload.sh:/work/offload.sh

define Build/Configure
	rm -rf $(NATIVE_BUILD_DIR)
	mkdir -p $(NATIVE_BUILD_DIR)
	$(NATIVE_PKG_RUN) -- /bin/sh /work/offload.sh configure $(GCC_DEVICE) $(NATIVE_JOBS)
endef

define Build/Compile
	$(NATIVE_PKG_RUN) -- /bin/sh /work/offload.sh compile $(GCC_DEVICE) $(NATIVE_JOBS)
endef

define Build/Install
	$(NATIVE_PKG_RUN) -- /bin/sh /work/offload.sh install $(GCC_DEVICE) $(NATIVE_JOBS)
endef

define Package/$(PKG_NAME)/install
	$(INSTALL_DIR) $(1)/usr
	$(CP) $(PKG_INSTALL_DIR)/usr/. $(1)/usr/
endef
endif
