include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kcodecs
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kcodecs-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=76f0addfb5874986937ac56dced732e22b26d0e85217fa53c7d176999ba1d8a5
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Codecs
KF6_DEPENDS:=+qt6base-core

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
