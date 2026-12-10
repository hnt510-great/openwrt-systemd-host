include $(TOPDIR)/rules.mk

PKG_NAME:=plasma-activities
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=95b6b1c64b0d4f4d0af56bffacf65477620d1320bc6ff2af8c41af93e71e5c01
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Plasma Activities
KF6_DEPENDS:=+qt6base-core +qt6base-dbus +qt6base-sql +kf6-kconfig +kf6-kcoreaddons

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kcoreaddons-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
