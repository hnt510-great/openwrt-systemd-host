include $(TOPDIR)/rules.mk

PKG_NAME:=layer-shell-qt
PKG_VERSION:=6.8.4
PKG_RELEASE:=2
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=56a82dfa65ac139561bc27c68768746ba4ad521eb85112b3c41308bf301c9130
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

# The shell integration subclasses private Qt Wayland types.
PKG_PREPARE_CONTENT_HASH:=1
PKG_FILE_DEPENDS+=$(PKG_INFO_DIR)/qt6waylandclient-dev.dev-hash

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=LayerShellQt
KF6_DEPENDS:=+qt6base-gui +qt6quick-qml +qt6waylandclient +libwayland +libxkbcommon

NATIVE_DEV_DEPENDS:=libwayland-dev libxkbcommon-dev qt6quick-dev qt6waylandclient-dev \
	wayland-protocols-dev
NATIVE_TOOL_DEPENDS:=wayland-scanner

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
