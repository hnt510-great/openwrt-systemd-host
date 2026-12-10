include $(TOPDIR)/rules.mk
PKG_NAME:=gtk-vnc
PKG_VERSION:=1.6.1
PKG_RELEASE:=1
PKG_SOURCE:=gtk-vnc-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gtk-vnc/1.6/
PKG_HASH:=a9ebc78e6d662c71ace0acb950b0bfa096e2d37427f7d7f81aac2d2ce96f8da4
PKG_BUILD_DIR:=$(BUILD_DIR)/gtk-vnc-$(PKG_VERSION)
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=glib2-dev libgtk3-dev libgnutls-dev libgcrypt-dev libjpeg-turbo-dev zlib-dev

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk
include $(INCLUDE_DIR)/gobject-introspection.mk

define Package/gtk-vnc
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=gtk-vnc
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +libgtk3 +libgnutls +libgcrypt +libjpeg +zlib
endef
MESON_ARGS += -Dintrospection=enabled -Dpulseaudio=disabled -Dsasl=disabled -Dwith-vala=disabled -Dgi-docs=disabled

define Package/gtk-vnc-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for gtk-vnc
  DEPENDS:=+gtk-vnc
endef

define Package/gtk-vnc-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(addprefix $(PKG_INSTALL_DIR)/usr/include/,*) $(1)/usr/include/
	$(CP) $(addprefix $(PKG_INSTALL_DIR)/usr/lib/,lib*vnc*.so) $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/*.pc $(1)/usr/lib/pkgconfig/
	$(INSTALL_DIR) $(1)/usr/share/gir-1.0
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/share/gir-1.0/*.gir $(1)/usr/share/gir-1.0/
endef

define Package/gtk-vnc/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so.* $(1)/usr/lib/
	[ ! -d $(PKG_INSTALL_DIR)/usr/lib/girepository-1.0 ] || $(CP) $(PKG_INSTALL_DIR)/usr/lib/girepository-1.0 $(1)/usr/lib/

endef

$(eval $(call BuildPackage,gtk-vnc))
$(eval $(call BuildPackage,gtk-vnc-dev))
