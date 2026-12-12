include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-knotifyconfig
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=knotifyconfig-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=85a6e1e6656de670b05db1ff0b170a88ba32c186f124dc98cfe5909772a59b37
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Notify Config
KF6_DEPENDS:=+qt6base-widgets +qt6base-dbus +libcanberra +kf6-kcompletion \
	+kf6-kconfig +kf6-ki18n +kf6-kio
KF6_CMAKE_OPTIONS:=-DUSE_DBUS=ON

NATIVE_DEV_DEPENDS:=kf6-kcompletion-dev kf6-kconfig-dev kf6-ki18n-dev kf6-kio-dev \
	kf6-kcodecs-dev kf6-kwidgetsaddons-dev \
	kf6-karchive-dev kf6-kbookmarks-dev kf6-kcolorscheme-dev kf6-kcoreaddons-dev kf6-kcrash-dev \
	kf6-kdbusaddons-dev kf6-kguiaddons-dev kf6-kiconthemes-dev kf6-kitemviews-dev \
	kf6-kjobwidgets-dev kf6-kservice-dev kf6-kwindowsystem-dev kf6-solid-dev libcanberra-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
