include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kjobwidgets
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kjobwidgets-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=b53d1b10e6731f7f590442c12247cffea001d1f1b6941ca54d076b184e7eb49c
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Job Widgets
KF6_DEPENDS:=+qt6base-widgets +qt6base-dbus +kf6-kcoreaddons +kf6-kwidgetsaddons \
	+kf6-knotifications
KF6_CMAKE_OPTIONS:=-DUSE_DBUS=ON

NATIVE_DEV_DEPENDS:=kf6-kcoreaddons-dev kf6-knotifications-dev kf6-kwidgetsaddons-dev \
	kf6-kconfig-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
