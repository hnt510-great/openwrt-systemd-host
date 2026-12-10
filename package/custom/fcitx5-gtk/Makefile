include $(TOPDIR)/rules.mk

PKG_NAME:=fcitx5-gtk
PKG_VERSION:=5.1.8
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.zst
PKG_SOURCE_URL:=https://download.fcitx-im.org/fcitx5/fcitx5-gtk/
PKG_HASH:=30624b941effec61e45c6f3e7012ae819c9f8809e34ee8bc39eba9d237bf6b11
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
NATIVE_DEV_DEPENDS:=extra-cmake-modules-dev fcitx5-dev libgtk3-dev gtk4-dev \
	libgraphene-dev libxkbcommon-dev libX11-dev
NATIVE_TOOL_DEPENDS:=gettext-tools
include $(INCLUDE_DIR)/package.mk

include $(INCLUDE_DIR)/cmake.mk

define Package/fcitx5-gtk
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=Fcitx5 GTK3 and GTK4 input modules
  DEPENDS:=+fcitx5 +libgtk3 +gtk4 +libxkbcommon +libX11
endef
CMAKE_OPTIONS += -DCMAKE_INSTALL_LIBDIR=lib \
	-DENABLE_GTK2_IM_MODULE=OFF -DENABLE_GTK3_IM_MODULE=ON \
	-DENABLE_GTK4_IM_MODULE=ON -DENABLE_GIR=OFF -DBUILD_ONLY_PLUGIN=ON

define Package/fcitx5-gtk/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/gtk-3.0 $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/gtk-4.0 $(1)/usr/lib/
	$(INSTALL_DIR) $(1)/usr/share/fcitx5-gtk
	$(INSTALL_DATA) ./files/immodules.cache $(1)/usr/share/fcitx5-gtk/
endef

define Package/fcitx5-gtk/postinst
#!/bin/sh
[ -n "$$IPKG_INSTROOT" ] || /usr/libexec/glib2-cache-update
exit 0
endef

$(eval $(call BuildPackage,fcitx5-gtk))
