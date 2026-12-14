include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kunitconversion
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kunitconversion-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=0b2b79fcc6f2e95f7fac698603bca151e87d0c08f2b6b9f4a997a4d29421d9c3
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KUnitConversion
KF6_DEPENDS:=+qt6base-core +qt6base-network +kf6-ki18n

NATIVE_DEV_DEPENDS:=kf6-ki18n-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
