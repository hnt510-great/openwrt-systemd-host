include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kitemmodels
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kitemmodels-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=76f2778d648536bbe64fc791113095138a2a5a55d06906111bc9d65d0f8b6061
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KItemModels
KF6_DEPENDS:=+qt6base-core +qt6quick-qml

NATIVE_DEV_DEPENDS:=qt6quick-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
