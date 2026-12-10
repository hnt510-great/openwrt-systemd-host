include $(TOPDIR)/rules.mk

PKG_NAME:=baobab
PKG_VERSION:=50.0
PKG_RELEASE:=1
PKG_SOURCE:=baobab-50.0.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/baobab/50/
PKG_HASH:=573c84f15f5f963a440500f6f43412c928ac2335f6b69dcb58f1a1fe5201024b
PKG_LICENSE:=GPL-2.0-or-later
PKG_LICENSE_FILES:=COPYING
NATIVE_DEV_DEPENDS:=gtk4-dev libadwaita-dev
NATIVE_TOOL_DEPENDS:=desktop-file-utils vala glib2-utils gettext-tools
GNOME_TITLE:=GNOME Disk Usage Analyzer
GNOME_DEPENDS:=+glib2 +gtk4 +libadwaita
GNOME_MESON_ARGS:=

include $(INCLUDE_DIR)/gnome-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
