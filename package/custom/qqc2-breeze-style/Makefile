include $(TOPDIR)/rules.mk

PKG_NAME:=qqc2-breeze-style
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=a98c73fd3b958110c092a69094d87992bcb72a420d14ad778993d5727c0cdfd4
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later
CMAKE_BINARY_SUBDIR:=build

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=QQC2 Breeze Style
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-dbus +qt6quick +qt6quick-controls2 +qt6quick-templates2 +kf6-kguiaddons +kf6-kconfig +kf6-kirigami +kf6-kcolorscheme +kf6-kiconthemes +libX11

NATIVE_DEV_DEPENDS:=kf6-kcolorscheme-dev kf6-kconfig-dev kf6-kguiaddons-dev kf6-kiconthemes-dev \
	kf6-kirigami-dev libX11-dev qt6quick-dev qt6shadertools-dev \
	kf6-ki18n-dev \
	kf6-karchive-dev kf6-kwidgetsaddons-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
