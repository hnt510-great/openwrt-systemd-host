include $(TOPDIR)/rules.mk

PKG_NAME:=upower
PKG_VERSION:=1.91.6
PKG_RELEASE:=1
PKG_SOURCE:=upower-v1.91.6.tar.gz
PKG_SOURCE_URL:=https://gitlab.freedesktop.org/upower/upower/-/archive/v1.91.6/
PKG_HASH:=a8c255b28c0995606d3a72f9602305691a5c2e6c0b33a2c59ed7d3972318a08c
PKG_LICENSE:=GPL-2.0-or-later
PKG_BUILD_DIR:=$(BUILD_DIR)/upower-v1.91.6
NATIVE_DEV_DEPENDS:=libgudev-dev systemd-dev polkit-dev
NATIVE_TOOL_DEPENDS:=glib2-utils gettext-tools libxml2-utils
GNOME_DEV_DEPENDS:=+polkit-dev
GNOME_TITLE:=Power device D-Bus service
GNOME_DEPENDS:=+glib2-gir +libgudev +libudev-systemd +polkit +libsystemd
GNOME_MESON_ARGS:=-Dsystemdsystemunitdir=/usr/lib/systemd/system -Dintrospection=enabled -Dman=false -Dgtk-doc=false -Didevice=disabled -Dpolkit=enabled -Dinstalled_tests=false -Dzshcompletiondir=no -Dos_backend=linux

include $(INCLUDE_DIR)/gnome-package.mk

define Build/Install
	$(call Build/Install/Meson)
	$(INSTALL_DIR) $(PKG_INSTALL_DIR)/usr/lib/systemd/system/upower.service.d
	$(INSTALL_DATA) ./files/openwrt.conf $(PKG_INSTALL_DIR)/usr/lib/systemd/system/upower.service.d/
endef

$(eval $(call BuildPackage,$(PKG_NAME)))

$(eval $(call BuildPackage,$(PKG_NAME)-dev))
