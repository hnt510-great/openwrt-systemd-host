include $(TOPDIR)/rules.mk

PKG_NAME:=plasma-integration
PKG_VERSION:=6.8.4
PKG_RELEASE:=2
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=5e276ef81c74d4dc3202e6b36f9080d8a2eb44408ec5a7f8f77fc116ca6c8c67
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

# KdePlatformTheme inherits the private Qt platform theme vtable.
PKG_PREPARE_CONTENT_HASH:=1
PKG_FILE_DEPENDS+=$(PKG_INFO_DIR)/qt6base-dev.dev-hash

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Plasma Qt platform theme integration
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-widgets +qt6base-dbus +qt6quick +qt6quick-controls2 +qt6waylandclient +kf6-kconfig +kf6-kconfigwidgets +kf6-ki18n +kf6-kiconthemes +kf6-kio +kf6-knotifications +kf6-kstatusnotifieritem +kf6-kwindowsystem +kf6-kxmlgui +kf6-kcolorscheme +kf6-kguiaddons +kf6-kjobwidgets +kf6-kcompletion +kf6-kwidgetsaddons +kf6-kcoreaddons +kf6-kservice +breeze +qqc2-breeze-style +libwayland +libX11 +libXcursor +libxcb +xdg-desktop-portal-kde
KF6_CMAKE_OPTIONS:=-DBUILD_QT5=OFF -DBUILD_QT6=ON

NATIVE_DEV_DEPENDS:=breeze-dev kf6-kcolorscheme-dev kf6-kcompletion-dev kf6-kconfigwidgets-dev \
	kf6-kcoreaddons-dev kf6-kguiaddons-dev kf6-ki18n-dev kf6-kiconthemes-dev kf6-kio-dev kf6-kjobwidgets-dev \
	kf6-knotifications-dev kf6-kservice-dev kf6-kstatusnotifieritem-dev kf6-kwidgetsaddons-dev \
	kf6-kwindowsystem-dev kf6-kxmlgui-dev libX11-dev libXcursor-dev libwayland-dev libxcb-dev \
	plasma-wayland-protocols-dev qqc2-breeze-style-dev qt6quick-dev qt6waylandclient-dev wayland-protocols-dev \
	xdg-desktop-portal-kde-dev \
	kf6-kcodecs-dev \
	kf6-karchive-dev \
	kf6-kbookmarks-dev kf6-kcrash-dev kf6-kdbusaddons-dev kf6-kglobalaccel-dev kf6-kitemviews-dev \
	kf6-solid-dev
NATIVE_TOOL_DEPENDS:=kf6-kconfig-dev wayland-scanner

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
