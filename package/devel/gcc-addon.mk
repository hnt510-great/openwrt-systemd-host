# SPDX-License-Identifier: GPL-2.0-only
# Device compilers, the COBOL runtime and the AMD host plugin share one source.
PKG_VERSION:=16.2.1
PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),1)
PKG_SOURCE_URL:=
gcc16_source:=$(shell python3 -B $(TOPDIR)/scripts/native-gcc16.py source)
PKG_SOURCE:=$(word 1,$(gcc16_source))
PKG_HASH:=$(word 2,$(gcc16_source))
PKG_LICENSE:=GPL-3.0-or-later WITH GCC-exception-3.1
PKG_LICENSE_FILES:=COPYING3 COPYING.RUNTIME
ifdef GCC_ADDON
  PKG_BUILD_PARALLEL:=1
  PKG_INSTALL:=1
  GCC_ADDON_PEER:=$(if $(filter cobol,$(GCC_ADDON)),gcc-cobol-frontend,gcc-plugin-$(GCC_ADDON))
endif

include $(INCLUDE_DIR)/package.mk

PKG_FILE_DEPENDS += $(TOPDIR)/package/devel/gcc-addon.mk $(TOPDIR)/toolchain/gcc/gcc16.json \
	$(TOPDIR)/scripts/native-gcc16.py $(TOPDIR)/scripts/native_build/bootstrap/gcc16.py \
	$(TOPDIR)/feeds/packages/devel/gcc/gcc16-series.json
NATIVE_BUILD_DIR:=$(PKG_BUILD_DIR)-build
NATIVE_RO_SRC:=1
GCC_TARGET:=x86_64-openwrt-linux-gnu
GCC_PRIVATE:=usr/lib/gcc/$(GCC_TARGET)/$(firstword $(subst ., ,$(PKG_VERSION)))

# Resolve each pin once when parsing the packaging rules, even on a warm
# build. The .version stamps contain ABI suffixes, not APK releases.
gcc_addon_pin = $(if $(filter 1,$(words $(2))),$(1) (=$(patsubst $(1)-%.apk,%,$(2))),\
	$(error Expected one $(1)-$(PKG_VERSION)-r*.apk in $(NATIVE_REPO_DIR), found $(words $(2))))
gcc_addon_dep = $(call gcc_addon_pin,$(1),$(notdir $(wildcard $(NATIVE_REPO_DIR)/$(1)-$(PKG_VERSION)-r*.apk)))
ifeq ($(DUMP)$(PKG_INPUTS_ONLY),)
  ifneq ($(filter-out clean clean-build force-clean-build download prepare refresh,$(or $(MAKECMDGOALS),all)),)
    GCC_ADDON_PINS:=$(call gcc_addon_dep,gcc), $(call gcc_addon_dep,$(GCC_ADDON_PEER))
  endif
endif

ifdef GCC_ADDON
define Package/gcc-addon
  SECTION:=devel
  CATEGORY:=Development
  URL:=https://gcc.gnu.org/
  DEPENDS:=@GCC_USE_VERSION_16 +gcc $(if $(GCC_DEVICE),+libgmp +libmpfr +libmpc)
  EXTRA_DEPENDS:=$(GCC_ADDON_PINS)
endef

define Build/Prepare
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
endif
