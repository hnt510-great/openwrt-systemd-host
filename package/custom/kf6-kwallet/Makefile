include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kwallet
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kwallet-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=be54f39d49e885dfae3edca9bd9beb1f38e728c1d635a40492692cc59a11b56c
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KWallet (client library)
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-widgets +qt6base-dbus +kf6-kconfig
KF6_CMAKE_OPTIONS:=-DBUILD_KSECRETD=OFF -DBUILD_KWALLETD=OFF -DBUILD_KWALLET_QUERY=OFF -DCMAKE_DISABLE_FIND_PACKAGE_KF6DocTools=ON

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev

NATIVE_DEV_DEPENDS+=libsecret-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
