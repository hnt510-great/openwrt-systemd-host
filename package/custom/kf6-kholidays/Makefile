include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kholidays
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kholidays-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=5001dbe25113d409001c293d807f50c27bb6e698769d10037517ea88af2cbc79
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KHolidays
KF6_DEPENDS:=+qt6base-core +qt6quick-qml

NATIVE_DEV_DEPENDS:=qt6quick-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
