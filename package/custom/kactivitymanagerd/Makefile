include $(TOPDIR)/rules.mk

PKG_NAME:=kactivitymanagerd
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=42c4a8da0068870c16a06cfc4396e3162859317815d7129df98fd4efd35ed88c
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later
CMAKE_BINARY_SUBDIR:=build

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=KActivityManagerD
KF6_DEPENDS:=+qt6base-core +qt6base-dbus +qt6base-widgets +qt6base-sql +qt6base-plugin-sqldrivers-sqlite +kf6-kdbusaddons +kf6-ki18n +kf6-kcrash +kf6-kio +kf6-kconfig +kf6-kcoreaddons +kf6-kglobalaccel +kf6-kservice +kf6-kwindowsystem +kf6-kxmlgui

NATIVE_DEV_DEPENDS:=boost-dev kf6-kconfig-dev kf6-kcoreaddons-dev kf6-kcrash-dev kf6-kdbusaddons-dev \
	kf6-kglobalaccel-dev kf6-ki18n-dev kf6-kio-dev kf6-kservice-dev kf6-kwindowsystem-dev kf6-kxmlgui-dev \
	kf6-karchive-dev kf6-kbookmarks-dev kf6-kcodecs-dev kf6-kcolorscheme-dev kf6-kcompletion-dev \
	kf6-kconfigwidgets-dev kf6-kguiaddons-dev kf6-kiconthemes-dev kf6-kitemviews-dev \
	kf6-kjobwidgets-dev kf6-kwidgetsaddons-dev kf6-solid-dev

KF6_RUNTIME_ONLY:=1
# Keep the published -dev description and rcc date for this release.
ifeq ($(PKG_VERSION)-r$(PKG_RELEASE),6.8.4-r1)
  Package/$(PKG_NAME)-dev/description:=$(KF6_PACKAGE_TITLE) development files
  PKG_SOURCE_DATE_EPOCH/6.8.4-r1:=1798567572
endif
include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
