include $(TOPDIR)/rules.mk

PKG_NAME:=kdecoration
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=1130a11becef73675e45e63896519e09c55519db724dc38134398ce0f149927a
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=KDecoration3
KF6_DEPENDS:=+qt6base-core +qt6base-gui +kf6-ki18n

NATIVE_DEV_DEPENDS:=kf6-ki18n-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
