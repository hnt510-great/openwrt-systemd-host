include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kded
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kded-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=76a458e8b554707e0b327c65757dabf4183602847ab895df20e530922a29fc1c
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KDED
KF6_DEPENDS:=+qt6base-core +qt6base-dbus +kf6-kconfig +kf6-kcoreaddons +kf6-kcrash +kf6-kdbusaddons +kf6-kservice
KF6_CMAKE_OPTIONS:=-DCMAKE_DISABLE_FIND_PACKAGE_KF6DocTools=ON

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kcoreaddons-dev kf6-kcrash-dev kf6-kdbusaddons-dev \
	kf6-kservice-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
