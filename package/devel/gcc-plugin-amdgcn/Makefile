# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=gcc-plugin-amdgcn
PKG_VERSION:=16.2.1
PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),1)
PKG_SOURCE_URL:=
gcc_plugin_source:=$(shell python3 -B $(TOPDIR)/scripts/native-gcc16.py source)
PKG_SOURCE:=$(word 1,$(gcc_plugin_source))
PKG_HASH:=$(word 2,$(gcc_plugin_source))
PKG_LICENSE:=GPL-3.0-or-later WITH GCC-exception-3.1
PKG_LICENSE_FILES:=COPYING3 COPYING.RUNTIME

include $(INCLUDE_DIR)/package.mk

PKG_FILE_DEPENDS += $(TOPDIR)/toolchain/gcc/gcc16.json $(TOPDIR)/scripts/native-gcc16.py \
	$(TOPDIR)/scripts/native_build/bootstrap/gcc16.py $(TOPDIR)/feeds/packages/devel/gcc/gcc16-series.json
NATIVE_BUILD_DIR:=$(PKG_BUILD_DIR)-build
NATIVE_RO_SRC:=1
GCC_PLUGIN_TARGET:=x86_64-openwrt-linux-gnu
GCC_PLUGIN_DIR:=usr/lib/gcc/$(GCC_PLUGIN_TARGET)/$(firstword $(subst ., ,$(PKG_VERSION)))
gcc_plugin_apks=$(notdir $(wildcard $(NATIVE_REPO_DIR)/$(1)-$(PKG_VERSION)-r*.apk))
gcc_plugin_pin=$(if $(filter 1,$(words $(call gcc_plugin_apks,$(1)))),$(1) (=$(patsubst $(1)-%.apk,%,$(call gcc_plugin_apks,$(1)))))

define Package/gcc-plugin-amdgcn
  SECTION:=libs
  CATEGORY:=Base system
  TITLE:=GNU OpenMP and OpenACC host plugin for AMD GCN
  URL:=https://gcc.gnu.org/
  DEPENDS:=@GCC_USE_VERSION_16 +gcc +libgomp
  EXTRA_DEPENDS:=$(call gcc_plugin_pin,gcc)$(if $(call gcc_plugin_pin,libgomp1),$(comma) $(call gcc_plugin_pin,libgomp1))
endef

define Build/Prepare
	test -n "$(call gcc_plugin_pin,gcc)" && test -n "$(call gcc_plugin_pin,libgomp1)"
	python3 -B $(SCRIPT_DIR)/native-gcc16.py prepare --stage m1 --dl "$(DL_DIR)" \
		--dest "$(PKG_BUILD_DIR)" --receipt "$(PKG_BUILD_DIR).source.json"
	$(Build/Patch)
endef

define Build/Configure
	rm -rf $(NATIVE_BUILD_DIR)
	mkdir -p $(NATIVE_BUILD_DIR)
	$(NATIVE_PKG_RUN) --script 'CFLAGS="$$$$CFLAGS -ffile-prefix-map=/work=/usr/src/gcc-$(PKG_VERSION)" \
		/work/src/libgomp/configure --prefix=/usr --libdir=/usr/lib --build=$(GCC_PLUGIN_TARGET) \
		--host=$(GCC_PLUGIN_TARGET) --target=$(GCC_PLUGIN_TARGET) --disable-multilib \
		--enable-shared --disable-static --enable-offload-targets=amdgcn-amdhsa'
endef

# Build just the three plugin objects against the installed GCC runtime.
define Build/Compile
	$(NATIVE_PKG_RUN) -- make -j$(NATIVE_JOBS) libgomp-plugin-gcn.la \
		libgomp_plugin_gcn_la_DEPENDENCIES= libgomp_plugin_gcn_la_LIBADD="-lgomp -ldl"
endef

define Package/gcc-plugin-amdgcn/install
	$(INSTALL_DIR) $(1)/usr/lib $(1)/$(GCC_PLUGIN_DIR)
	$(CP) $(NATIVE_BUILD_DIR)/.libs/libgomp-plugin-gcn.so.1* $(1)/usr/lib/
	ln -s ../../../libgomp-plugin-gcn.so.1 $(1)/$(GCC_PLUGIN_DIR)/libgomp-plugin-gcn.so
endef

$(eval $(call BuildPackage,gcc-plugin-amdgcn))
