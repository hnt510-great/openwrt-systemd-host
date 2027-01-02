include $(TOPDIR)/rules.mk

PKG_NAME:=gnome-text-editor
PKG_VERSION:=51.1
PKG_RELEASE:=1
PKG_SOURCE:=gnome-text-editor-51.1.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gnome-text-editor/51/
PKG_HASH:=16ce911c453f9eb7d881647d146f4aee0d34fe79964d36c419899b964fb337f6
PKG_LICENSE:=GPL-3.0-or-later
PKG_LICENSE_FILES:=COPYING
NATIVE_DEV_DEPENDS:=gtk4-dev gtksourceview-dev libadwaita-dev libspelling-dev \
	icu-dev
NATIVE_TOOL_DEPENDS:=desktop-file-utils glib2-utils gettext-tools
GNOME_TITLE:=GNOME Text Editor
GNOME_DEPENDS:=+glib2 +gtk4 +gtksourceview +libadwaita +libspelling +icu
GNOME_MESON_ARGS:=-Deditorconfig=disabled -Ddevelopment=false

include $(INCLUDE_DIR)/gnome-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
