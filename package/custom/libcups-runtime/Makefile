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
PKG_LICENSE_FILES:=LICENSE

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
  are installed. The existing feed's build-only libcups is independent.
endef

NATIVE_CONFIGURE_ARGS += \
	--with-components=core --with-tls=openssl \
	--disable-acl --disable-dbus --with-dnssd=no --disable-gssapi \
	--disable-libusb --disable-pam --disable-slp \
	--without-perl --without-python --without-php

define Build/Compile
	$(call Build/Compile/Default,-C cups libcups.so.2)
endef

define Package/libcups-runtime/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_BUILD_DIR)/cups/libcups.so.2 $(1)/usr/lib/
endef

$(eval $(call BuildPackage,libcups-runtime))
