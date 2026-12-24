include $(TOPDIR)/rules.mk

PKG_NAME:=gnome-shell
PKG_VERSION:=51.2
PKG_RELEASE:=1
PKG_SOURCE:=gnome-shell-51.2.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gnome-shell/51/
PKG_HASH:=70c9439d8f1956acafa92e301c3d95f4f113757db2c1273561d046d2eb5f5399
PKG_LICENSE:=GPL-2.0-or-later
NATIVE_DEV_DEPENDS:=libgirepository2-dev at-spi2-core-dev systemd-dev libXext-dev libXfixes-dev \
	gnome-autoar-dev libarchive-dev libsoup3-dev gjs-dev mutter-dev gcr4-dev \
	gtk4-dev libadwaita-dev libxml2-dev polkit-dev gsettings-desktop-schemas-dev \
	gnome-desktop-dev json-glib-dev librsvg-dev glycin-dev \
	evolution-data-server-dev libgdm-dev libibus-dev accountsservice-dev \
	upower-dev libgweather-dev libpulse-dev libsecret-dev libpipewire-dev \
	gstreamer1-dev gst1-plugins-base-dev
NATIVE_TOOL_DEPENDS:=python3 blueprint-compiler gjs glib2-utils gettext-tools \
	libxml2-utils
GNOME_TITLE:=GNOME Shell
GNOME_DEPENDS:=+libgirepository2 +gnome-autoar +libsoup3 +libgio-gnutls +ca-bundle +gjs +mutter +gcr4 +gtk4 +libadwaita +libxml2 +polkit-gir +gsettings-desktop-schemas +gnome-desktop +json-glib +librsvg +glycin +evolution-data-server +libgdm +libibus +accountsservice +upower +libgweather +libpulse +libsecret +gnome-settings-daemon +adwaita-icons +pipewire +libgstreamer1 +gst1-mod-videoconvertscale +gst1-mod-opengl +gst1-mod-vpx +gst1-mod-matroska
GNOME_MESON_ARGS:=-Dnetworkmanager=false -Dportal_helper=false -Dsystemd=true -Dcamera_monitor=true -Dtests=false -Dman=false -Dgtk_doc=false

include $(INCLUDE_DIR)/gnome-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
