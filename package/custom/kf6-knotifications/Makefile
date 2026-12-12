include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-knotifications
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=knotifications-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=829ad19135c82bda43bb5ae7a936e47d9e271091403bba43461cc3e970b9bb9f
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Notifications
KF6_DEPENDS:=+qt6base-gui +qt6base-dbus +qt6quick-qml +libcanberra +kf6-kconfig
KF6_CMAKE_OPTIONS:=-DUSE_DBUS=ON

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev libcanberra-dev qt6quick-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
