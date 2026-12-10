include $(TOPDIR)/rules.mk

PKG_NAME:=tpm2-tss
PKG_VERSION:=4.2.3
PKG_RELEASE:=1
PKG_SOURCE:=tpm2-tss-4.2.3.tar.gz
PKG_SOURCE_URL:=https://github.com/tpm2-software/tpm2-tss/releases/download/4.2.3/
PKG_HASH:=8c383fca3ccc1c37c4103ecc7b10e8bfad5663bd4968237d02e9fd8367c8dae5
PKG_BUILD_DIR:=$(BUILD_DIR)/tpm2-tss-$(PKG_VERSION)
PKG_LICENSE:=BSD-2-Clause
PKG_INSTALL:=1
PKG_FIXUP:=autoreconf
PKG_BUILD_PARALLEL:=1

include $(INCLUDE_DIR)/package.mk

define Package/tpm2-tss
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=tpm2-tss GNOME platform dependency
  DEPENDS:=+libopenssl +libjson-c +libuuid +libusb-1.0
endef

NATIVE_DEV_DEPENDS:=libopenssl-dev libjson-c-dev util-linux-dev libusb-1.0-dev
NATIVE_CONFIGURE_ARGS += --disable-doxygen-doc --disable-static --disable-fapi --disable-policy --disable-tcti-spi-helper --disable-tcti-i2c-helper --disable-tcti-pcap --with-udevrulesdir=/usr/lib/udev/rules.d --with-sysusersdir=/usr/lib/sysusers.d --with-tmpfilesdir=/usr/lib/tmpfiles.d

define Package/tpm2-tss-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=tpm2-tss development files
  DEPENDS:=+tpm2-tss +libopenssl-dev +libjson-c-dev +util-linux-dev +libusb-1.0-dev
endef

define Package/tpm2-tss-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/*.pc $(1)/usr/lib/pkgconfig/
endef

define Package/tpm2-tss/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so.* $(1)/usr/lib/
	[ ! -d $(PKG_INSTALL_DIR)/usr/lib/tpm2-tss-$(PKG_VERSION) ] || $(CP) $(PKG_INSTALL_DIR)/usr/lib/tpm2-tss-$(PKG_VERSION) $(1)/usr/lib/
endef

$(eval $(call BuildPackage,tpm2-tss))
$(eval $(call BuildPackage,tpm2-tss-dev))
