include $(TOPDIR)/rules.mk
PKG_NAME:=libvte3
PKG_VERSION:=0.84.3
PKG_RELEASE:=1
PKG_SOURCE:=vte-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/vte/0.84/
PKG_HASH:=eb3cfccf16d394956ab3f339115aa20b0c736ffbd279daf980a660deb70f985d
PKG_BUILD_DIR:=$(BUILD_DIR)/vte-$(PKG_VERSION)
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=glib2-dev libgtk3-dev libpcre2-dev liblz4-dev libgnutls-dev icu-dev fribidi-dev zlib-dev

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk
include $(INCLUDE_DIR)/gobject-introspection.mk

define Package/libvte3
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=libvte3
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +libgtk3 +libpcre2 +liblz4 +libgnutls +icu +fribidi +zlib +libstdcpp
endef
MESON_ARGS += -Dgtk3=true -Dgtk4=false -Dgir=true -Dvapi=false -Ddocs=false -Dapp=false -Dglade=false -D_systemd=false

define Package/libvte3-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for libvte3
  DEPENDS:=+libvte3 +libgtk3-dev
endef

define Package/libvte3-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(addprefix $(PKG_INSTALL_DIR)/usr/include/,*) $(1)/usr/include/
	$(CP) $(addprefix $(PKG_INSTALL_DIR)/usr/lib/,libvte*.so) $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/*.pc $(1)/usr/lib/pkgconfig/
	$(INSTALL_DIR) $(1)/usr/share/gir-1.0
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/share/gir-1.0/*.gir $(1)/usr/share/gir-1.0/
endef

define Package/libvte3/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so.* $(1)/usr/lib/
	[ ! -d $(PKG_INSTALL_DIR)/usr/lib/girepository-1.0 ] || $(CP) $(PKG_INSTALL_DIR)/usr/lib/girepository-1.0 $(1)/usr/lib/

endef

$(eval $(call BuildPackage,libvte3))
$(eval $(call BuildPackage,libvte3-dev))
