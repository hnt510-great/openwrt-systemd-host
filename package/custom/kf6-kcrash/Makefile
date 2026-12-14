include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kcrash
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kcrash-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=4ce5e146185f01044cc31b3b06ad7b1c3e089e06f06cdd2de2ee79264c769559
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Crash Handler
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-test +libX11 +kf6-kcoreaddons
KF6_CMAKE_OPTIONS:=-DWITH_X11=ON

NATIVE_DEV_DEPENDS:=kf6-kcoreaddons-dev libX11-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
