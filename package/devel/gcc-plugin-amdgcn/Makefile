# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=gcc-plugin-amdgcn
SCAN_DEPS = ../gcc-addon.mk ../gcc-addon-pack.mk
GCC_ADDON_PEER:=libgomp1
include $(TOPDIR)/package/devel/gcc-addon.mk

define Package/gcc-plugin-amdgcn
  SECTION:=libs
  CATEGORY:=Base system
  TITLE:=GNU OpenMP and OpenACC host plugin for AMD GCN
  URL:=https://gcc.gnu.org/
  DEPENDS:=@GCC_USE_VERSION_16 +gcc +libgomp
  EXTRA_DEPENDS:=$(GCC_ADDON_PINS)
endef

define Build/Prepare
	python3 -B $(SCRIPT_DIR)/native-gcc16.py prepare --stage m1 --dl "$(DL_DIR)" \
		--dest "$(PKG_BUILD_DIR)" --receipt "$(PKG_BUILD_DIR).source.json"
	$(Build/Patch)
endef

define Build/Configure
	rm -rf $(NATIVE_BUILD_DIR)
	mkdir -p $(NATIVE_BUILD_DIR)
	$(NATIVE_PKG_RUN) --script 'CFLAGS="$$$$CFLAGS -ffile-prefix-map=/work=/usr/src/gcc-$(PKG_VERSION)" \
		/work/src/libgomp/configure --prefix=/usr --libdir=/usr/lib --build=$(GCC_TARGET) \
		--host=$(GCC_TARGET) --target=$(GCC_TARGET) --disable-multilib \
		--enable-shared --disable-static --enable-offload-targets=amdgcn-amdhsa'
endef

# Build just the three plugin objects against the installed GCC runtime.
define Build/Compile
	$(NATIVE_PKG_RUN) -- make -j$(NATIVE_JOBS) libgomp-plugin-gcn.la \
		libgomp_plugin_gcn_la_DEPENDENCIES= libgomp_plugin_gcn_la_LIBADD="-lgomp -ldl"
endef

define Package/gcc-plugin-amdgcn/install
	$(INSTALL_DIR) $(1)/usr/lib $(1)/$(GCC_PRIVATE)
	$(CP) $(NATIVE_BUILD_DIR)/.libs/libgomp-plugin-gcn.so.1* $(1)/usr/lib/
	ln -s ../../../libgomp-plugin-gcn.so.1 $(1)/$(GCC_PRIVATE)/libgomp-plugin-gcn.so
endef

$(eval $(call BuildPackage,gcc-plugin-amdgcn))
