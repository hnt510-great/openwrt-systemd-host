include $(TOPDIR)/rules.mk

PKG_NAME:=plasma-activities-stats
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=3b5b8f8e2812bfb8144fcb4fc00a4180b24586760e8d58b619a9daf3a4bbb594
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Plasma Activities Stats
KF6_DEPENDS:=+qt6base-core +qt6base-dbus +qt6base-sql +kf6-kconfig +kf6-kcoreaddons +plasma-activities

NATIVE_DEV_DEPENDS:=boost-dev kf6-kconfig-dev kf6-kcoreaddons-dev plasma-activities-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
