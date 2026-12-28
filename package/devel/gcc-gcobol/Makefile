# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk
PKG_NAME:=gcc-gcobol
SCAN_DEPS = ../gcc-addon.mk ../gcc-addon-pack.mk
GCC_ADDON:=cobol
include $(TOPDIR)/package/devel/gcc-addon.mk

NATIVE_DEV_DEPENDS:=libxml2-dev
NATIVE_TOOL_DEPENDS:=gcc-cobol-frontend

define Package/libgcobol2
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=GNU COBOL runtime
  DEPENDS:=@GCC_USE_VERSION_16 +libxml2 +libstdcpp +libquadmath
endef

define Package/gcc-gcobol
  $(call Package/gcc-addon)
  TITLE:=GNU COBOL development files
  DEPENDS+=+gcc-cobol-frontend +libgcobol2 +libxml2-dev
  EXTRA_DEPENDS:=$(GCC_ADDON_PINS), libgcobol2 (=$(or $(ELF_REBUILD_libgcobol2_$(PKG_VERSION)-r$(PKG_RELEASE)),$(PKG_VERSION)-r$(PKG_RELEASE)))
endef

define Package/gcc-full
  $(call Package/gcc-addon)
  TITLE:=Complete GCC development toolchain
  DEPENDS+=+gcc-libitm +gcc-sanitizers +gcc-gfortran +gcc-objcxx +gcc-go +gcc-gm2 +gcc-algol68 \
	+gcc-gnat +gcc-gdc +gcc-gcobol +gcc-offload-nvptx +gcc-offload-amdgcn +gcc-multilib +zoneinfo-core
endef

define Build/Configure
	rm -rf $(NATIVE_BUILD_DIR)
	mkdir -p $(NATIVE_BUILD_DIR)
	$(NATIVE_PKG_RUN) --script 'command -v gcobol && /work/src/libgcobol/configure \
		--build=$(GCC_TARGET) --host=$(GCC_TARGET) --target=$(GCC_TARGET) \
		--prefix=/usr --libdir=/usr/lib --enable-libgcobol --with-gcc-major-version-only \
		--disable-multilib --with-target-libxml2-include=/usr/include/libxml2 --with-target-libxml2-lib=/usr/lib'
endef

define Build/Compile
	$(NATIVE_PKG_RUN) -- make -j$(NATIVE_JOBS) LIBQUADLIB=-lquadmath LIBQUADLIB_DEP=
endef

define Build/Install
	$(NATIVE_PKG_RUN) -- make DESTDIR=/work/destdir LIBQUADLIB=-lquadmath LIBQUADLIB_DEP= install
endef

define Package/libgcobol2/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libgcobol.so.2* $(1)/usr/lib/
endef

define Package/gcc-gcobol/install
	$(INSTALL_DIR) $(1)/$(GCC_PRIVATE)
	$(CP) $(PKG_INSTALL_DIR)/$(GCC_PRIVATE)/cobol $(1)/$(GCC_PRIVATE)/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libgcobol.a $(PKG_INSTALL_DIR)/usr/lib/libgcobol.spec $(1)/$(GCC_PRIVATE)/
	ln -s ../../../libgcobol.so.2 $(1)/$(GCC_PRIVATE)/libgcobol.so
endef

define Package/gcc-full/install
	true
endef

$(eval $(call BuildPackage,libgcobol2))
$(eval $(call BuildPackage,gcc-gcobol))
$(eval $(call BuildPackage,gcc-full))
