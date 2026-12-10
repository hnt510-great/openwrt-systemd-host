include $(TOPDIR)/rules.mk

PKG_NAME:=mozjs140
PKG_VERSION:=140.17.0
PKG_RELEASE:=1
PKG_SOURCE:=firefox-$(PKG_VERSION)esr.source.tar.xz
PKG_SOURCE_URL:=https://archive.mozilla.org/pub/firefox/releases/$(PKG_VERSION)esr/source/
PKG_HASH:=4d6ed3b18b2069c55bab12d8ba95da6013ac0b036d8a031df8b9f39a25d05c33
PKG_BUILD_DIR:=$(BUILD_DIR)/firefox-$(PKG_VERSION)
PKG_LICENSE:=MPL-2.0
PKG_LICENSE_FILES:=LICENSE
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=zlib-dev icu-dev
NATIVE_TOOL_DEPENDS:=python3 rust cargo rust-std cbindgen clang llvm-tools
NATIVE_EXTRA_ENV:=MOZ_NOSPAM=1 MOZBUILD_STATE_PATH=/work/src/.mozbuild CBINDGEN=/usr/bin/cbindgen
PKG_UNPACK:=xzcat $(DL_DIR)/$(PKG_SOURCE) | $(TAR) -C $(BUILD_DIR) -xf -

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/rust-values.mk

define Package/mozjs140
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=SpiderMonkey 140 JavaScript engine for GJS
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +libstdcpp +libatomic +zlib +icu
endef

MOZJS_OBJDIR:=openwrt-build

define Build/Configure
	$(INSTALL_DIR) $(PKG_BUILD_DIR)/$(MOZJS_OBJDIR)
	$(NATIVE_PKG_RUN) $(RUST_NATIVE_ENV) -- /usr/bin/bash -ec '\
		cd /work/src/$(MOZJS_OBJDIR); \
		exec /usr/bin/python3 ../configure.py --enable-project=js \
			--host=$(RUSTC_TARGET_ARCH) --target=$(RUSTC_TARGET_ARCH) \
			--prefix=/usr --libdir=/usr/lib --disable-jemalloc --disable-strip \
			--disable-debug-symbols --with-system-zlib --with-system-icu'
endef

define Build/Compile
	+$(NATIVE_PKG_RUN) $(RUST_NATIVE_ENV) $(if $(MAKE_JOBSERVER),--jobserver-auth="$(MAKE_JOBSERVER)") -- \
		/usr/bin/make -C /work/src/$(MOZJS_OBJDIR) $(NATIVE_MAKE_JOB_ARG)
endef

define Build/Install
	$(NATIVE_PKG_RUN) $(RUST_NATIVE_ENV) -- \
		/usr/bin/make -C /work/src/$(MOZJS_OBJDIR) DESTDIR=/work/destdir install
	$(SED) 's|^Cflags: |Cflags: -DXP_UNIX |' $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/mozjs-140.pc
endef

define Package/mozjs140-dev
  $(call Package/mozjs140)
  TITLE+= development files
  DEPENDS:=+mozjs140
endef

define Package/mozjs140-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/*.pc $(1)/usr/lib/pkgconfig/
	$(SED) 's|^libdir=.*|libdir=$$$${prefix}/lib|;s|^includedir=.*|includedir=$$$${prefix}/include|' $(1)/usr/lib/pkgconfig/mozjs-140.pc
endef

define Package/mozjs140/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libmozjs-140.so* $(1)/usr/lib/
endef

$(eval $(call BuildPackage,mozjs140))

$(eval $(call BuildPackage,mozjs140-dev))
