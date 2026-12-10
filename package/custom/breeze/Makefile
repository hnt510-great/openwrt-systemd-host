include $(TOPDIR)/rules.mk

PKG_NAME:=breeze
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=ebda867fc134719273291839ae05ea1e678989b5c822d724549d59612be907c5
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Breeze theme and decoration
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-widgets +qt6base-dbus +qt6svg +qt6quick +kf6-kcoreaddons +kf6-kcolorscheme +kf6-kconfig +kf6-kguiaddons +kf6-ki18n +kf6-kiconthemes +kf6-kwindowsystem +kf6-frameworkintegration +kf6-kcmutils +kdecoration
KF6_CMAKE_OPTIONS:=-DBUILD_QT5=OFF -DBUILD_QT6=ON

NATIVE_DEV_DEPENDS:=kdecoration-dev kf6-frameworkintegration-dev kf6-kcmutils-dev kf6-kcolorscheme-dev \
	kf6-kcoreaddons-dev kf6-kguiaddons-dev kf6-ki18n-dev kf6-kiconthemes-dev kf6-kwindowsystem-dev \
	qt6quick-dev qt6svg-dev \
	kf6-karchive-dev kf6-kwidgetsaddons-dev \
	kf6-kcodecs-dev kf6-kconfigwidgets-dev kf6-kglobalaccel-dev kf6-kitemviews-dev kf6-kxmlgui-dev
NATIVE_TOOL_DEPENDS:=kf6-kconfig-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
