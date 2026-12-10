include $(TOPDIR)/rules.mk

PKG_NAME:=knighttime
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=4a18703f9957bf451d0729bfd5d58eef1fe9f09c79003f59201db6f8a249bd73
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=KNightTime
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-dbus +qt6positioning +kf6-kconfig +kf6-kcoreaddons +kf6-kdbusaddons +kf6-kholidays +kf6-ki18n

NATIVE_DEV_DEPENDS:=kf6-kcoreaddons-dev kf6-kdbusaddons-dev kf6-kholidays-dev kf6-ki18n-dev \
	qt6positioning-dev
NATIVE_TOOL_DEPENDS:=kf6-kconfig-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
