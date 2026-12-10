include $(TOPDIR)/rules.mk

PKG_NAME:=gjs
PKG_VERSION:=1.90.2
PKG_RELEASE:=1
PKG_SOURCE:=gjs-1.90.2.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gjs/1.90/
PKG_HASH:=f52c8e3d4185a6436dde44f9f2311684c9afa7eb68a5b2a98e3355343ba6f261
PKG_LICENSE:=LGPL-2.1-or-later
NATIVE_DEV_DEPENDS:=libgirepository2-dev mozjs140-dev icu-dev libffi-dev libcairo-dev
NATIVE_TOOL_DEPENDS:=glib2-utils dbus
GNOME_DEV_DEPENDS:=+libgirepository2-dev +mozjs140-dev +libffi-dev +libcairo-dev
GNOME_TITLE:=GNOME JavaScript runtime
GNOME_DEPENDS:=+libgirepository2 +mozjs140 +icu-full-data +glib2-gir +libffi +libcairo +libstdcpp
GNOME_MESON_ARGS:=-Dreadline=disabled -Dprofiler=disabled -Dinstalled_tests=false -Dskip_gtk_tests=true

include $(INCLUDE_DIR)/gnome-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))

$(eval $(call BuildPackage,$(PKG_NAME)-dev))
