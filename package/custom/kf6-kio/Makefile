include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kio
PKG_VERSION:=6.32.0
PKG_RELEASE:=1
PKG_SOURCE:=kio-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.32/
PKG_HASH:=d16d302a3db7a140703082f0a9a7c7127a5bff795c497f2ae7f8cbb53b100b59
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KIO
KF6_DEPENDS:=+qt6base-widgets +qt6base-network +qt6base-concurrent +qt6base-xml \
	+qt6base-dbus +qt6waylandclient +libacl +libmount +libX11 +kf6-karchive \
	+kf6-kbookmarks +kf6-kcolorscheme +kf6-kcompletion +kf6-kconfig \
	+kf6-kcoreaddons +kf6-kcrash +kf6-kdbusaddons +kf6-kguiaddons +kf6-ki18n \
	+kf6-kiconthemes +kf6-kitemviews +kf6-kjobwidgets +kf6-kservice +kf6-solid \
	+kf6-kwallet +kf6-kwidgetsaddons +kf6-kwindowsystem
KF6_CMAKE_OPTIONS:=-DUSE_DBUS=ON -DKIOCORE_ONLY=OFF -DKIOGUI_ONLY=OFF \
	-DBUILD_DESIGNERPLUGIN=OFF -DWITH_X11=ON -DWITH_WAYLAND=ON
# Qt Test is required by KIO's configure step but not linked by the shipped
# libraries, so it stays a build-only dependency.

NATIVE_DEV_DEPENDS:=kf6-karchive-dev kf6-kbookmarks-dev kf6-kcolorscheme-dev kf6-kcompletion-dev \
	kf6-kconfig-dev kf6-kcoreaddons-dev kf6-kcrash-dev kf6-kdbusaddons-dev kf6-kguiaddons-dev kf6-ki18n-dev \
	kf6-kiconthemes-dev kf6-kitemviews-dev kf6-kjobwidgets-dev kf6-kservice-dev kf6-kwallet-dev \
	kf6-kwidgetsaddons-dev kf6-kwindowsystem-dev kf6-solid-dev libX11-dev libacl-dev libwayland-dev \
	qt6waylandclient-dev wayland-protocols-dev \
	kf6-kcodecs-dev
NATIVE_TOOL_DEPENDS:=wayland-scanner

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
