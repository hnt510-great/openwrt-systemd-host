include $(TOPDIR)/rules.mk

PKG_NAME:=aurorae
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=6d91de8d57fdbbc52848aeda4338a5f7b1cd08b674e586dd42b28cf4952fd526
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Aurorae window decorations
KF6_DEPENDS:=+qt6base-core +qt6base-dbus +qt6base-widgets +qt6quick +qt6tools +kf6-kcolorscheme +kf6-kconfig +kf6-kcoreaddons +kf6-ki18n +kf6-kcmutils +kf6-knewstuff +kf6-kpackage +kf6-ksvg +kdecoration

NATIVE_DEV_DEPENDS:=kdecoration-dev kf6-kcmutils-dev kf6-kcolorscheme-dev kf6-kconfig-dev \
	kf6-kcoreaddons-dev kf6-ki18n-dev kf6-knewstuff-dev kf6-kpackage-dev kf6-ksvg-dev qt6quick-dev \
	qt6tools-dev \
	kf6-kguiaddons-dev \
	kf6-karchive-dev kf6-kcodecs-dev kf6-kconfigwidgets-dev kf6-kglobalaccel-dev \
	kf6-kiconthemes-dev kf6-kitemviews-dev kf6-kwidgetsaddons-dev kf6-kxmlgui-dev \
	kf6-attica-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
