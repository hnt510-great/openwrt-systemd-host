include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kpackage
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kpackage-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=ccf924749aa2e1a16c003bd04a9739632259d38883e82b52a9d98fe79f13429e
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Package
KF6_DEPENDS:=+qt6base-core +qt6base-dbus +kf6-karchive +kf6-kcoreaddons +kf6-ki18n
KF6_CMAKE_OPTIONS:=-DUSE_DBUS=ON -DCMAKE_DISABLE_FIND_PACKAGE_KF6DocTools=ON

NATIVE_DEV_DEPENDS:=kf6-karchive-dev kf6-kcoreaddons-dev kf6-ki18n-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
