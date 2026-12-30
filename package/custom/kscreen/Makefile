include $(TOPDIR)/rules.mk

PKG_NAME:=kscreen
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=faf7c05ad5bcdb74413bd2a5d9918fb9ca3398bf79aea39a10880994d4406bec
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=KScreen display management
KF6_DEPENDS:=+qt6base-gui +qt6quick-controls2 +qt6waylandclient +kf6-kconfig +kf6-kdbusaddons +kf6-ki18n +kf6-kitemmodels +kf6-kcmutils +kf6-ksvg +kf6-kxmlgui +kf6-kcrash +kf6-kimageformats +libkscreen +libplasma +plasma5support +layer-shell-qt

NATIVE_DEV_DEPENDS:=kf6-kcmutils-dev kf6-kcrash-dev kf6-kdbusaddons-dev kf6-ki18n-dev \
	kf6-kimageformats-dev kf6-ksvg-dev kf6-kxmlgui-dev layer-shell-qt-dev libkscreen-dev libplasma-dev \
	plasma5support-dev qt6quick-dev qt6waylandclient-dev wayland-protocols-dev \
	kf6-kcoreaddons-dev \
	kf6-karchive-dev kf6-kcodecs-dev kf6-kcolorscheme-dev kf6-kconfigwidgets-dev \
	kf6-kglobalaccel-dev kf6-kguiaddons-dev kf6-kiconthemes-dev kf6-kitemmodels-dev kf6-kitemviews-dev \
	kf6-kwidgetsaddons-dev kf6-kirigami-dev kf6-kpackage-dev kf6-kservice-dev kf6-kwindowsystem-dev qt6svg-dev
NATIVE_TOOL_DEPENDS:=kf6-kconfig-dev

KF6_RUNTIME_ONLY:=1
include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
