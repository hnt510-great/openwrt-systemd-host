include $(TOPDIR)/rules.mk

PKG_NAME:=gnome-tweaks
PKG_VERSION:=49.0
PKG_RELEASE:=1
PKG_SOURCE:=gnome-tweaks-49.0.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gnome-tweaks/49/
PKG_HASH:=b3909bdcb4905b68427d6ab581e01f436dff8e5c0a389b1e0b14500f18806ebb
PKG_LICENSE:=GPL-3.0-or-later
PKG_LICENSE_FILES:=LICENSES/GPL-3.0
NATIVE_DEV_DEPENDS:=gtk4-dev libadwaita-dev python3-gobject-dev libgudev-dev \
	gsettings-desktop-schemas-dev
NATIVE_TOOL_DEPENDS:=desktop-file-utils python3 glib2-utils gettext-tools
GNOME_TITLE:=GNOME Tweaks
GNOME_DEPENDS:=+python3-gobject +python3 +gtk4 +libadwaita +libgudev +libnotify +gnome-desktop +gsettings-desktop-schemas +gnome-shell
GNOME_MESON_ARGS:=-Dpython.bytecompile=-1

include $(INCLUDE_DIR)/gnome-package.mk

define Build/Install
	$(call Build/Install/Meson)
	$(NATIVE_PKG_RUN) --script '/usr/bin/python3 -m compileall -q -o 2 \
		-s /work/destdir -p / /work/destdir/usr/lib/python*/site-packages'
endef

$(eval $(call BuildPackage,$(PKG_NAME)))
