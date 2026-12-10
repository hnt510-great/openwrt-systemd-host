include $(TOPDIR)/rules.mk

PKG_NAME:=gnome-control-center
PKG_VERSION:=51.2.1
PKG_RELEASE:=1
PKG_SOURCE:=gnome-control-center-51.2.1.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gnome-control-center/51/
PKG_HASH:=6dab67eab50ec842ae55c797b180b853b8a8d3f0292cf4325a081fbb5b75ffc1
PKG_LICENSE:=GPL-2.0-or-later
NATIVE_DEV_DEPENDS:=tecla-dev gnome-settings-daemon-dev json-glib-dev \
	gsound-dev gtk4-dev libadwaita-dev accountsservice-dev \
	colord-dev gnome-desktop-dev gsettings-desktop-schemas-dev libxml2-dev \
	libpulse-dev upower-dev libgudev-dev libepoxy-dev gcr4-dev libpwquality-dev \
	polkit-dev libibus-dev libgtop-dev libudisks2-dev libsecret-dev libgnutls-dev \
	krb5-dev libxkbcommon-dev
NATIVE_TOOL_DEPENDS:=blueprint-compiler glib2-utils gettext-tools
GNOME_TITLE:=GNOME Settings for the netifd desktop
GNOME_DEPENDS:=+gsound +gtk4 +libadwaita +tecla +accountsservice +colord +gnome-desktop +gnome-settings-daemon +gsettings-desktop-schemas +libxml2 +libpulse-mainloop-glib +upower +libgudev +libepoxy +gcr4 +libpwquality +polkit +libibus +libgtop +libudisks2 +libsecret +libgnutls +krb5-libs +libxkbcommon +json-glib
GNOME_MESON_ARGS:=-Ddisabled_panels=network,wwan,bluetooth,wacom,online-accounts,printers,color -Dtests=false -Ddocumentation=false -Dsnap=false -Dmalcontent=false -Dlocation-services=disabled -Dibus=true

include $(INCLUDE_DIR)/gnome-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
