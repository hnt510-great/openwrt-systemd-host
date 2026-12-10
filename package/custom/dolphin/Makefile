include $(TOPDIR)/rules.mk

PKG_NAME:=dolphin
PKG_VERSION:=26.08.3
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/release-service/26.08.3/src/
PKG_HASH:=8d73851ba561f81b9aa27bba53157a59d9eeaa548fd82f0c9c2167b5a7c4a65d
PKG_LICENSE:=GPL-2.0-or-later

KF6_SECTION:=utils
KF6_CATEGORY:=Utilities
KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Dolphin (KDE file manager)
KF6_DEPENDS:=+qt6base-core +qt6base-concurrent +qt6base-widgets +qt6base-gui +qt6base-dbus \
	+qt6multimedia +qt6multimedia-widgets +qt6waylandclient \
	+kf6-kcmutils +kf6-knewstuff +kf6-kcoreaddons +kf6-ki18n +kf6-kdbusaddons \
	+kf6-kbookmarks +kf6-kconfig +kf6-kio +kf6-kparts +kf6-solid +kf6-kiconthemes \
	+kf6-kcompletion +kf6-ktextwidgets +kf6-knotifications +kf6-kcrash \
	+kf6-kwindowsystem +kf6-kwidgetsaddons +kf6-kcodecs +kf6-kguiaddons +kf6-kcolorscheme \
	+kf6-kfilemetadata +kf6-kuserfeedback
KF6_CMAKE_OPTIONS:=-DCMAKE_DISABLE_FIND_PACKAGE_KF6DocTools=ON \
	-DCMAKE_DISABLE_FIND_PACKAGE_PackageKitQt6=ON \
	-DCMAKE_DISABLE_FIND_PACKAGE_KF6Baloo=ON \
	-DCMAKE_DISABLE_FIND_PACKAGE_KF6BalooWidgets=ON

NATIVE_DEV_DEPENDS:=kf6-kbookmarks-dev kf6-kcmutils-dev kf6-kcodecs-dev kf6-kcolorscheme-dev \
	kf6-kcompletion-dev kf6-kconfig-dev kf6-kcoreaddons-dev kf6-kcrash-dev kf6-kdbusaddons-dev \
	kf6-kfilemetadata-dev kf6-kguiaddons-dev kf6-ki18n-dev kf6-kiconthemes-dev kf6-kio-dev kf6-knewstuff-dev \
	kf6-knotifications-dev kf6-kparts-dev kf6-ktextwidgets-dev kf6-kuserfeedback-dev kf6-kwidgetsaddons-dev \
	kf6-kwindowsystem-dev kf6-solid-dev qt6multimedia-dev qt6waylandclient-dev \
	kf6-karchive-dev kf6-sonnet-dev \
	kf6-kitemviews-dev kf6-kjobwidgets-dev kf6-kservice-dev \
	kf6-kconfigwidgets-dev kf6-kglobalaccel-dev kf6-kxmlgui-dev \
	kf6-attica-dev kf6-kpackage-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
