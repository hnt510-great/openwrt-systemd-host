include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kxmlgui
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kxmlgui-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=c0aaf2b8d5438a628ad061dba3aa637f1144bf1d8aa65e051c4d8f2da9100ff4
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=XML GUI
KF6_DEPENDS:=+qt6base-widgets +qt6base-network +qt6base-printsupport +qt6base-dbus \
	+kf6-kcoreaddons +kf6-kitemviews +kf6-kconfig +kf6-kconfigwidgets \
	+kf6-kguiaddons +kf6-ki18n +kf6-kiconthemes +kf6-kwidgetsaddons \
	+kf6-kglobalaccel
KF6_CMAKE_OPTIONS:=-DUSE_DBUS=ON

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kconfigwidgets-dev kf6-kcoreaddons-dev kf6-kglobalaccel-dev \
	kf6-kguiaddons-dev kf6-ki18n-dev kf6-kiconthemes-dev kf6-kitemviews-dev kf6-kwidgetsaddons-dev \
	kf6-kcodecs-dev kf6-kcolorscheme-dev \
	kf6-karchive-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
