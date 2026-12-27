include $(TOPDIR)/rules.mk

PKG_NAME:=union
PKG_VERSION:=6.8.4
PKG_RELEASE:=2
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=4a6df78894c1d6b6591316e291a69bf2451d6d3059e632a52e99921c1ba2f615
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Union styling framework
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-widgets +qt6base-dbus +qt6svg +qt6quick +qt6quick-controls2 +kf6-kirigami +kf6-kcoreaddons +kf6-kguiaddons +kf6-kconfig +kf6-kiconthemes +kf6-kcolorscheme +kf6-karchive +libplasma +zlib
KF6_CMAKE_OPTIONS:=-DBUILD_INPUT_CSS=OFF -DBUILD_INPUT_PLASMASVG=OFF -DBUILD_TOOLS=OFF

NATIVE_DEV_DEPENDS:=kf6-karchive-dev kf6-kcolorscheme-dev kf6-kconfig-dev kf6-kcoreaddons-dev \
	kf6-kguiaddons-dev kf6-kiconthemes-dev kf6-kirigami-dev libplasma-dev qt6quick-dev qt6shadertools-dev \
	qt6svg-dev zlib-dev \
	kf6-ki18n-dev \
	kf6-kwidgetsaddons-dev
NATIVE_TOOL_DEPENDS:=qt6shadertools-dev spirv-tools

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
