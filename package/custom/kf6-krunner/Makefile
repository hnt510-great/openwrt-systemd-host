include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-krunner
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=krunner-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=341d42de71ca271a626e4556b591266cbb86cd273e8bdd010fec7e2a032a5d8c
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KRunner
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-dbus +kf6-kconfig +kf6-kcoreaddons +kf6-ki18n +kf6-kitemmodels +kf6-kwindowsystem

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kcoreaddons-dev kf6-ki18n-dev kf6-kitemmodels-dev \
	kf6-kwindowsystem-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
