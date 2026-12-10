include $(TOPDIR)/rules.mk

PKG_NAME:=gnome-calculator
PKG_VERSION:=51.1
PKG_RELEASE:=1
PKG_SOURCE:=gnome-calculator-51.1.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gnome-calculator/51/
PKG_HASH:=03edf5972adc020b7e872233caba42f759e9879fc4b96f014580f136179c4fa0
PKG_LICENSE:=GPL-3.0-or-later
PKG_LICENSE_FILES:=COPYING
NATIVE_DEV_DEPENDS:=gtk4-dev libadwaita-dev gtksourceview-dev libsoup3-dev \
	libxml2-dev libmpfr-dev libmpc-dev libgmp-dev
NATIVE_TOOL_DEPENDS:=vala blueprint-compiler glib2-utils gettext-tools
GNOME_TITLE:=GNOME Calculator
GNOME_DEPENDS:=+glib2-gir +gtk4 +libadwaita +gtksourceview +libsoup3 +libxml2 +libmpfr +libmpc +libgmp
GNOME_MESON_ARGS:=-Dgcalc=false -Dgci=false -Dapp=true -Ddoc=false -Dui-tests=false -Ddisable-introspection=true -Dlibpath=/usr/lib

include $(INCLUDE_DIR)/gnome-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
