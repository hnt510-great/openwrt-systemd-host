include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kiconthemes
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kiconthemes-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=02a08e602b9107030af9343a7e9d55e977d977e10952cde8ec6767ff44126484
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Icon Themes
KF6_DEPENDS:=+qt6base-widgets +qt6base-dbus +qt6quick +qt6svg +kf6-karchive +kf6-ki18n \
	+kf6-kwidgetsaddons +kf6-kcolorscheme +kf6-breeze-icons
KF6_CMAKE_OPTIONS:=-DKICONTHEMES_USE_QTQUICK=ON -DUSE_BreezeIcons=ON -DUSE_DBUS=ON

NATIVE_DEV_DEPENDS:=kf6-breeze-icons-dev kf6-karchive-dev kf6-kcolorscheme-dev kf6-kconfig-dev kf6-ki18n-dev \
	kf6-kwidgetsaddons-dev qt6quick-dev qt6svg-dev \
	kf6-kguiaddons-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
