include $(TOPDIR)/rules.mk

PKG_NAME:=cups-runtime
PKG_VERSION:=2.4.21
PKG_RELEASE:=1
PKG_SOURCE:=cups-$(PKG_VERSION)-source.tar.gz
PKG_SOURCE_URL:=https://github.com/OpenPrinting/cups/releases/download/v$(PKG_VERSION)/
PKG_HASH:=7ec48cf2a818266a31f8c38cb4c986c689f7776605de83b352a55e7281bea70f
PKG_BUILD_DIR:=$(BUILD_DIR)/cups-$(PKG_VERSION)
PKG_BUILD_PARALLEL:=1
PKG_LICENSE:=Apache-2.0
PKG_LICENSE_FILES:=LICENSE NOTICE
PKG_CPE_ID:=cpe:/a:openprinting:cups

NATIVE_DEV_DEPENDS:=zlib-dev libopenssl-dev libcrypt-compat-dev

include $(INCLUDE_DIR)/package.mk

define Package/libcups-runtime
  SECTION:=libs
  CATEGORY:=Libraries
  SUBMENU:=Printing
  TITLE:=CUPS client library for desktop applications
  URL:=https://openprinting.github.io/cups/
  DEPENDS:=+zlib +libpthread +libopenssl +libcrypt-compat
endef

define Package/libcups-runtime/description
  The libcups.so.2 client library required by Electron applications.
  No printing daemon, filters, discovery service or command-line tools
  are installed.
endef

NATIVE_CONFIGURE_ARGS += \
	--with-components=core --with-tls=openssl \
	--disable-acl --disable-dbus --with-dnssd=no --disable-gssapi \
	--disable-libusb --disable-pam --disable-slp \
	--without-perl --without-python --without-php

define Package/libcupsimage
  SECTION:=libs
  CATEGORY:=Libraries
  SUBMENU:=Printing
  TITLE:=CUPS raster image library
  URL:=https://openprinting.github.io/cups/
  DEPENDS:=+libcups-runtime
endef

define Package/libcups-dev
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=CUPS client headers, link libraries and build metadata
  DEPENDS:=+libcups-runtime +libcupsimage +zlib-dev +libopenssl-dev +libcrypt-compat-dev
endef

define Build/Compile
	$(call Build/Compile/Default,-C cups libcups.so.2 libcupsimage.so.2)
endef

define Build/Install
	$(call Build/Install/Default,-C cups install-libs install-headers)
endef

define Package/libcups-runtime/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libcups.so.2 $(1)/usr/lib/
endef

define Package/libcupsimage/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libcupsimage.so.2 $(1)/usr/lib/
endef

define Package/libcups-dev/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/cups-config $(1)/usr/bin/
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/cups.pc $(1)/usr/lib/pkgconfig/
	$(CP) $(PKG_INSTALL_DIR)/usr/include/cups $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libcups{,image}.so $(1)/usr/lib/
endef

$(eval $(call BuildPackage,libcups-runtime))
$(eval $(call BuildPackage,libcupsimage))
$(eval $(call BuildPackage,libcups-dev))
