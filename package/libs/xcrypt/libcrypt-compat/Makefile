include $(TOPDIR)/rules.mk
include ../libxcrypt-common.mk

PKG_NAME:=libcrypt-compat
PKG_RELEASE:=1
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
PKG_BUILD_DIR:=$(BUILD_DIR)/libcrypt-compat/$(PKG_SOURCE_NAME)-$(PKG_VERSION)

include $(INCLUDE_DIR)/package.mk

define Package/libcrypt-compat
$(Package/libxcrypt/Default)
  TITLE+= - libc compatibility
  DEPENDS:=@USE_GLIBC
endef

Package/libcrypt-compat/description=$(Package/libxcrypt/description)

define Package/libcrypt-compat-dev
$(Package/libxcrypt/Default)
  TITLE+= - libc compatibility (development files)
  DEPENDS:=+libcrypt-compat
endef

NATIVE_TOOL_DEPENDS:=perl

NATIVE_CONFIGURE_ARGS += \
	--with-pic \
	--enable-year2038 \
	--disable-xcrypt-compat-files \
	--enable-obsolete-api=glibc \
	--enable-hashes=glibc,bcrypt \
	--disable-static

define Package/libcrypt-compat-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/*.h $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libcrypt.so $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/libxcrypt.pc $(1)/usr/lib/pkgconfig/libcrypt.pc
endef

define Package/libcrypt-compat/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libcrypt.so.* $(1)/usr/lib/
endef

$(eval $(call BuildPackage,libcrypt-compat))
$(eval $(call BuildPackage,libcrypt-compat-dev))
