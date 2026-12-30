include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kcoreaddons
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kcoreaddons-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=911158054cc15842fdef00f6777c8de3365fd2e730b4c7470242032c5fa64e02
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Core Addons
KF6_DEPENDS:=+qt6base-core +qt6base-dbus +qt6base-network +qt6quick-qml +libudev-systemd
KF6_CMAKE_OPTIONS:=-DKCOREADDONS_USE_QML=ON -DUSE_DBUS=ON -DENABLE_INOTIFY=ON

NATIVE_DEV_DEPENDS:=qt6quick-dev systemd-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
