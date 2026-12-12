include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kwidgetsaddons
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kwidgetsaddons-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=3d4dcdf574b6437683754e4b19ab82d40e73e0c910473a1822c592b16e1bab31
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Widgets Addons
KF6_DEPENDS:=+qt6base-widgets

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
