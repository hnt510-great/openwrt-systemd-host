include $(TOPDIR)/rules.mk

PKG_NAME:=gtksourceview
PKG_VERSION:=5.22.1
PKG_RELEASE:=1
PKG_SOURCE:=gtksourceview-5.22.1.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gtksourceview/5.22/
PKG_HASH:=b06b636c44e6bd6381ba7f9f737953492b1ef493ab2b18985426192001bcc2b3
PKG_LICENSE:=LGPL-2.1-or-later
PKG_LICENSE_FILES:=COPYING
NATIVE_DEV_DEPENDS:=gtk4-dev libxml2-dev fribidi-dev fontconfig-dev \
	libpango-dev libpcre2-dev
NATIVE_TOOL_DEPENDS:=vala libxml2-utils glib2-utils gettext-tools
GNOME_DEV_DEPENDS:=+gtk4-dev +libxml2-dev
GNOME_TITLE:=GTK4 source code editing widget
GNOME_DEPENDS:=+glib2-gir +gtk4 +libxml2 +fribidi +fontconfig +libpango +libpcre2
GNOME_MESON_ARGS:=-Dintrospection=enabled -Dvapi=true -Ddocumentation=false -Dsysprof=false -Dbuild-testsuite=false -Dinstall-tests=false

include $(INCLUDE_DIR)/gnome-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))

$(eval $(call BuildPackage,$(PKG_NAME)-dev))
