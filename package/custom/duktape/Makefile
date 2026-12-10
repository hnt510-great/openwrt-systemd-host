include $(TOPDIR)/rules.mk

PKG_NAME:=duktape
PKG_VERSION:=2.7.0
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://duktape.org/
PKG_HASH:=90f8d2fa8b5567c6899830ddef2c03f3c27960b11aca222fa17aa7ac613c2890
PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=LICENSE.txt
PKG_INSTALL:=1

include $(INCLUDE_DIR)/package.mk

define Package/libduktape
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=Duktape JavaScript engine library
  URL:=https://duktape.org/
endef

define Package/libduktape-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Duktape JavaScript engine development files
  URL:=https://duktape.org/
  DEPENDS:=+libduktape
endef

define Build/Configure
endef

define Build/Compile
	$(NATIVE_PKG_RUN) --script ' \
		$$$${CC:-gcc} $$$${CPPFLAGS:-} $$$${CFLAGS:-} -fPIC -shared \
			-Wl,-soname,libduktape.so.207 $$$${LDFLAGS:-} \
			-o libduktape.so.207 src/duktape.c -lm && \
		sed -e "s|@PREFIX@|/usr|g" -e "s|@LIBDIR@|/lib|g" \
			-e "s|@VERSION@|$(PKG_VERSION)|g" duktape.pc.in \
			> duktape.pc \
	'
endef

define Build/Install
	$(INSTALL_DIR) $(PKG_INSTALL_DIR)/usr/include $(PKG_INSTALL_DIR)/usr/lib/pkgconfig
	$(CP) $(PKG_BUILD_DIR)/src/duktape.h $(PKG_BUILD_DIR)/src/duk_config.h $(PKG_INSTALL_DIR)/usr/include/
	$(CP) $(PKG_BUILD_DIR)/libduktape.so.207 $(PKG_INSTALL_DIR)/usr/lib/
	$(LN) libduktape.so.207 $(PKG_INSTALL_DIR)/usr/lib/libduktape.so
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/duktape.pc $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/
endef

define Package/libduktape/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libduktape.so.207 $(1)/usr/lib/
endef

define Package/libduktape-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/duktape.h $(PKG_INSTALL_DIR)/usr/include/duk_config.h $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libduktape.so $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/duktape.pc $(1)/usr/lib/pkgconfig/
endef

$(eval $(call BuildPackage,libduktape))
$(eval $(call BuildPackage,libduktape-dev))
