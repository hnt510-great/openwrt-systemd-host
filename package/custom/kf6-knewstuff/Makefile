include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-knewstuff
PKG_VERSION:=6.32.0
PKG_RELEASE:=1
PKG_SOURCE:=knewstuff-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.32/
PKG_HASH:=91ee15856bb831d1f4022fb45c8b29b15be6e9330bbc8447fadeee9d6f16ab27
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=NewStuff
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-widgets +qt6base-xml \
	+qt6base-network +qt6base-dbus +qt6quick +qt6quick-widgets \
	+kf6-attica +kf6-karchive +kf6-kconfig +kf6-kcoreaddons +kf6-ki18n \
	+kf6-kcmutils +kf6-kirigami +kf6-kpackage +kf6-kwidgetsaddons
# Syndication is only used by the optional OPDS provider.
KF6_CMAKE_OPTIONS:=-DBUILD_DESIGNERPLUGIN=OFF \
	-DCMAKE_DISABLE_FIND_PACKAGE_KF6Syndication=ON

NATIVE_DEV_DEPENDS:=kf6-attica-dev kf6-karchive-dev kf6-kcmutils-dev kf6-kconfig-dev kf6-kcoreaddons-dev \
	kf6-ki18n-dev kf6-kirigami-dev kf6-kpackage-dev kf6-kwidgetsaddons-dev qt6quick-dev \
	kf6-kcodecs-dev kf6-kcolorscheme-dev kf6-kconfigwidgets-dev kf6-kglobalaccel-dev \
	kf6-kguiaddons-dev kf6-kiconthemes-dev kf6-kitemviews-dev kf6-kxmlgui-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
