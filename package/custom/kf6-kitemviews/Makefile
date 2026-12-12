include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kitemviews
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kitemviews-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=92acbe7ce1e264bfc9061ad4dbf81736392da3c57ff7635d2bcafd221cbe8314
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Item Views
KF6_DEPENDS:=+qt6base-widgets

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
