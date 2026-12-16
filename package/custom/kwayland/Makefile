include $(TOPDIR)/rules.mk

PKG_NAME:=kwayland
PKG_VERSION:=6.8.4
PKG_RELEASE:=2
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=fa2a755774a1682bfb7f3ace23fbfe277b1295518d6c02a90aca75da2382abab
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

# The surface adapter uses the private QWaylandWindow class and its signals.
PKG_PREPARE_CONTENT_HASH:=1
PKG_FILE_DEPENDS+=$(PKG_INFO_DIR)/qt6waylandclient-dev.dev-hash

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=KWayland
KF6_DEPENDS:=+qt6base-gui +qt6base-concurrent +qt6waylandclient +libwayland +libmesa

NATIVE_DEV_DEPENDS:=libmesa-dev libwayland-dev plasma-wayland-protocols-dev qt6waylandclient-dev \
	wayland-protocols-dev
NATIVE_TOOL_DEPENDS:=wayland-scanner

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
