include $(TOPDIR)/rules.mk
PKG_NAME:=libgtk3
PKG_VERSION:=3.24.52
PKG_RELEASE:=1
PKG_SOURCE:=gtk-3.24.52.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gtk/3.24/
PKG_HASH:=80931fa472a77b9a164f6740e3c0b444fac6770054632d35a7ff9d679e5e7b9f
PKG_BUILD_DIR:=$(BUILD_DIR)/gtk-$(PKG_VERSION)
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=glib2-dev dbus-dev systemd-dev at-spi2-core-dev libpango-dev harfbuzz-dev fribidi-dev libexpat-dev libgdk-pixbuf-dev libcairo-dev libepoxy-dev libwayland-dev wayland-protocols-dev libxkbcommon-dev libmesa-dev libjpeg-turbo-dev libpng-dev libtiff-dev fontconfig-dev libX11-dev libXext-dev libXrender-dev libXrandr-dev libXi-dev libXcursor-dev libXfixes-dev libXdamage-dev libXcomposite-dev
NATIVE_TOOL_DEPENDS:=glib2-utils libxml2-utils wayland-scanner

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk
include $(INCLUDE_DIR)/gobject-introspection.mk

define Package/libgtk3
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=libgtk3
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +glib2-gir +glib2-utils +at-spi2-core +libpango +libgdk-pixbuf +libcairo +libepoxy +libwayland +libxkbcommon +libmesa +libjpeg +libpng +libtiff +fontconfig +adwaita-icons \
	+libX11 +libXext +libXrender +libXrandr +libXi +libXcursor +libXfixes +libXdamage +libXcomposite
endef
MESON_ARGS += -Dintrospection=true -Dx11_backend=true -Dxinerama=no -Dwayland_backend=true -Dbroadway_backend=false -Dquartz_backend=false -Dwin32_backend=false -Dprint_backends=file -Dcolord=no -Dgtk_doc=false -Dman=false -Ddemos=false -Dexamples=false -Dtests=false -Dinstalled_tests=false

define Package/libgtk3-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for libgtk3
  DEPENDS:=+libgtk3 +libpango-dev +libgdk-pixbuf-dev +at-spi2-core-dev +libcairo-dev \
	+libXi-dev +libXrandr-dev +libXcursor-dev +libXfixes-dev +libXcomposite-dev +libXdamage-dev \
	+libwayland-dev +libxkbcommon-dev +libepoxy-dev
endef

define Package/libgtk3-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(addprefix $(PKG_INSTALL_DIR)/usr/include/,gtk-3.0 gail-3.0) $(1)/usr/include/
	$(CP) $(addprefix $(PKG_INSTALL_DIR)/usr/lib/,libgtk-3.so libgdk-3.so libgailutil-3.so) $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/*.pc $(1)/usr/lib/pkgconfig/
	$(INSTALL_DIR) $(1)/usr/share/gir-1.0
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/share/gir-1.0/*.gir $(1)/usr/share/gir-1.0/
endef

define Package/libgtk3/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/gtk-query-immodules-3.0 $(1)/usr/bin/
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so.* $(1)/usr/lib/
	[ ! -d $(PKG_INSTALL_DIR)/usr/lib/girepository-1.0 ] || $(CP) $(PKG_INSTALL_DIR)/usr/lib/girepository-1.0 $(1)/usr/lib/
	$(INSTALL_DIR) $(1)/usr/share
	$(CP) $(PKG_INSTALL_DIR)/usr/share/glib-2.0 $(1)/usr/share/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/themes $(1)/usr/share/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/gtk-3.0 $(1)/usr/lib/
endef

define Package/libgtk3/postinst
#!/bin/sh
[ -n "$$IPKG_INSTROOT" ] || /usr/libexec/glib2-cache-update
exit 0
endef
$(eval $(call BuildPackage,libgtk3))
$(eval $(call BuildPackage,libgtk3-dev))
