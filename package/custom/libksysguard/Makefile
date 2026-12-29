include $(TOPDIR)/rules.mk

PKG_NAME:=libksysguard
PKG_VERSION:=6.8.4
PKG_RELEASE:=2
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=3e74b305d1b6a649ccd1184d6c9222cc7f4365c1d01b0369114573b9b761fbea
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=libksysguard
KF6_DEPENDS:=+qt6base-dbus +qt6base-network +qt6base-widgets +qt6quick +kf6-kcoreaddons +kf6-kconfig +kf6-ki18n +kf6-kauth +kf6-kservice +kf6-kpackage +kf6-knewstuff +kf6-solid +zlib +libnl +libpcap +libcap +libsensors +libdrm +libudev-systemd

NATIVE_DEV_DEPENDS:=kf6-kauth-dev kf6-kcoreaddons-dev kf6-ki18n-dev kf6-knewstuff-dev kf6-kpackage-dev \
	kf6-kservice-dev kf6-solid-dev libcap-dev libdrm-dev libnl-dev libpcap-dev libsensors-dev qt6quick-dev \
	systemd-dev zlib-dev \
	kf6-attica-dev kf6-karchive-dev
NATIVE_TOOL_DEPENDS:=kf6-kauth kf6-kconfig-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
