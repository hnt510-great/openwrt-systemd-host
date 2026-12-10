include $(TOPDIR)/rules.mk
PKG_NAME:=libosinfo
PKG_VERSION:=1.12.0
PKG_RELEASE:=1
PKG_SOURCE:=libosinfo-1.12.0.tar.xz
PKG_SOURCE_URL:=https://gitlab.com/libosinfo/libosinfo/-/releases/v1.12.0/downloads/
PKG_HASH:=ad8557ece26793da43d26de565e3d68ce2ee6bfb8d0113b7cc7dfe07f6bfc6b6
PKG_BUILD_DIR:=$(BUILD_DIR)/libosinfo-$(PKG_VERSION)
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=glib2-dev libxml2-dev libxslt-dev libsoup3-dev libsqlite3-dev libpsl-dev libidn2-dev libnghttp2-dev
NATIVE_TOOL_DEPENDS:=glib2-utils

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk
include $(INCLUDE_DIR)/gobject-introspection.mk

define Package/libosinfo
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=libosinfo
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +glib2-gir +libxml2 +libxslt +libsoup3 +pciids +usbids
endef
MESON_ARGS += -Denable-introspection=enabled -Denable-vala=disabled -Denable-tests=false -Denable-gtk-doc=false -Dlibsoup-abi=3.0
MESON_ARGS += -Dwith-pci-ids-path=/usr/share/hwdata/pci.ids \
	-Dwith-usb-ids-path=/usr/share/hwdata/usb.ids

define Package/libosinfo-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for libosinfo
  DEPENDS:=+libosinfo
endef

define Package/libosinfo-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(addprefix $(PKG_INSTALL_DIR)/usr/include/,*) $(1)/usr/include/
	$(CP) $(addprefix $(PKG_INSTALL_DIR)/usr/lib/,libosinfo*.so) $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/*.pc $(1)/usr/lib/pkgconfig/
	$(INSTALL_DIR) $(1)/usr/share/gir-1.0
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/share/gir-1.0/*.gir $(1)/usr/share/gir-1.0/
endef

define Package/libosinfo/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so.* $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/girepository-1.0 $(1)/usr/lib/
endef

$(eval $(call BuildPackage,libosinfo))
$(eval $(call BuildPackage,libosinfo-dev))
