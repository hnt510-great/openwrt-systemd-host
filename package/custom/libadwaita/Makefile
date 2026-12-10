include $(TOPDIR)/rules.mk

PKG_NAME:=libadwaita
PKG_VERSION:=1.10.0
PKG_RELEASE:=1
PKG_SOURCE:=libadwaita-1.10.0.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/libadwaita/1.10/
PKG_HASH:=b1bf56239269d101a6391ad4553c910eff9cc6170b803916405477ef60a66c84
PKG_LICENSE:=LGPL-2.1-or-later
NATIVE_DEV_DEPENDS:=gtk4-dev fribidi-dev
NATIVE_TOOL_DEPENDS:=vala glib2-utils gettext-tools
GNOME_DEV_DEPENDS:=+gtk4-dev +fribidi-dev
GNOME_TITLE:=GNOME adaptive widgets
GNOME_DEPENDS:=+gtk4 +fribidi
GNOME_MESON_ARGS:=-Dintrospection=enabled -Dvapi=true -Ddocumentation=false -Dgtk_doc=false -Dtests=false -Dexamples=false

include $(INCLUDE_DIR)/gnome-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))

$(eval $(call BuildPackage,$(PKG_NAME)-dev))
