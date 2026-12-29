include $(TOPDIR)/rules.mk

PKG_NAME:=konsole
PKG_VERSION:=26.12.0
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/release-service/26.12.0/src/
PKG_HASH:=91713d56582b28da2545a12498791a40e53ffa1387945e2f23ace7b99ec3e3aa
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_TITLE:=Konsole terminal emulator
KF6_SECTION:=utils
KF6_CATEGORY:=Utilities
KF6_SUBMENU:=Terminal
KF6_PACKAGE_TITLE:=Konsole (KDE terminal emulator)
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-widgets +qt6base-printsupport \
	+qt6base-dbus +qt6base-network +qt6base-xml +qt6multimedia \
	+qt6waylandclient +qt6base-plugin-platforms-xcb +icu \
	+libX11 +libxkbcommon +kf6-breeze-icons +kf6-kbookmarks +kf6-kconfig \
	+kf6-kconfigwidgets \
	+kf6-kcoreaddons +kf6-kcrash +kf6-kdbusaddons +kf6-kglobalaccel \
	+kf6-kguiaddons +kf6-ki18n +kf6-kiconthemes +kf6-kio +kf6-knewstuff \
	+kf6-knotifications +kf6-knotifyconfig +kf6-kparts +kf6-kpty \
	+kf6-kservice +kf6-ktextwidgets +kf6-kwidgetsaddons +kf6-kwindowsystem \
	+kf6-kxmlgui
KF6_CMAKE_OPTIONS:=-DWITH_LIBSSH=OFF -DWITH_X11=ON -DUSE_DBUS=ON

NATIVE_DEV_DEPENDS:=icu-dev kf6-breeze-icons-dev kf6-kbookmarks-dev kf6-kconfig-dev kf6-kconfigwidgets-dev \
	kf6-kcoreaddons-dev kf6-kcrash-dev kf6-kdbusaddons-dev kf6-kglobalaccel-dev kf6-kguiaddons-dev \
	kf6-ki18n-dev kf6-kiconthemes-dev kf6-kio-dev kf6-knewstuff-dev kf6-knotifications-dev \
	kf6-knotifyconfig-dev kf6-kparts-dev kf6-kpty-dev kf6-kservice-dev kf6-ktextwidgets-dev \
	kf6-kwidgetsaddons-dev kf6-kwindowsystem-dev kf6-kxmlgui-dev libX11-dev libxkbcommon-dev \
	qt6multimedia-dev qt6waylandclient-dev \
	kf6-kcodecs-dev kf6-kcolorscheme-dev \
	kf6-karchive-dev kf6-kcompletion-dev kf6-sonnet-dev \
	kf6-kitemviews-dev kf6-kjobwidgets-dev kf6-solid-dev \
	kf6-attica-dev kf6-kpackage-dev

NATIVE_DEV_DEPENDS+=libutempter-dev

KF6_RUNTIME_ONLY:=1
include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
