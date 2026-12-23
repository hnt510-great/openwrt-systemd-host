include $(TOPDIR)/rules.mk

PKG_NAME:=evince
PKG_VERSION:=48.7
PKG_RELEASE:=1
PKG_SOURCE:=evince-48.7.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/evince/48/
PKG_HASH:=a8f2a33fd417a9def45373ed2254a3129c702731115682471b457da047b6b830
PKG_LICENSE:=GPL-2.0-or-later
PKG_LICENSE_FILES:=COPYING
NATIVE_DEV_DEPENDS:=dbus-dev libgtk3-dev libhandy-dev libsecret-dev \
	gsettings-desktop-schemas-dev libarchive-dev libtiff-dev poppler-dev \
	libxml2-dev
NATIVE_TOOL_DEPENDS:=desktop-file-utils gtk4 glib2-utils gettext-tools libxml2-utils
GNOME_TITLE:=GNOME Document Viewer
GNOME_DEPENDS:=+glib2-gir +libgtk3 +libhandy +libsecret +gsettings-desktop-schemas +libarchive +libtiff +poppler +libxml2
GNOME_MESON_ARGS:=-Dplatform=gnome -Dviewer=true -Dpreviewer=true -Dthumbnailer=true -Dnautilus=false -Dcomics=enabled -Ddjvu=disabled -Ddvi=disabled -Dpdf=enabled -Dps=disabled -Dtiff=enabled -Dxps=disabled -Dgtk_doc=false -Duser_doc=false -Dintrospection=false -Ddbus=true -Dkeyring=enabled -Dgtk_unix_print=enabled -Dthumbnail_cache=disabled -Dmultimedia=disabled -Dgspell=disabled -Dsystemduserunitdir=/usr/lib/systemd/user

include $(INCLUDE_DIR)/gnome-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
