include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-prison
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=prison-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=adac17d22a3cf040f5807552b5148ad7ebb47444e506380fd5fd54ed4933c45c
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Prison
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6quick +libqrencode
KF6_CMAKE_OPTIONS:=-DWITH_DMTX=OFF -DWITH_ZXING=OFF -DWITH_MULTIMEDIA=OFF

NATIVE_DEV_DEPENDS:=qt6quick-dev libqrencode-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
