include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-sonnet
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=sonnet-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=d854349eda3b4197406f6c3619ba5d2dc5140eb56bc3ff0b40ab957d6ec0f015
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Sonnet spell checking
KF6_DEPENDS:=+qt6base-core +qt6base-widgets +qt6base-opengl +qt6quick +zlib +hunspell +hunspell-en
KF6_CMAKE_OPTIONS:=-DSONNET_USE_QML=ON

NATIVE_DEV_DEPENDS:=qt6quick-dev zlib-dev

NATIVE_DEV_DEPENDS+=hunspell-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
