include $(TOPDIR)/rules.mk

PKG_NAME:=libkscreen
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=e30322e2260f2d261aac6e52ed2178a6d252e193aa644f94d68819e3ba46e613
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=libkscreen
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-dbus +qt6waylandclient +libwayland

NATIVE_DEV_DEPENDS:=libwayland-dev plasma-wayland-protocols-dev qt6waylandclient-dev wayland-protocols-dev
NATIVE_TOOL_DEPENDS:=wayland-scanner

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
