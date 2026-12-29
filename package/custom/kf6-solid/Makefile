include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-solid
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=solid-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=01c936b4d9e1282431cce631d78fd2d27386f5cece2e1141d45fb925d23a659c
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Solid device integration
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-xml +qt6base-dbus +libudev-systemd \
	+libmount
KF6_CMAKE_OPTIONS:=-DUSE_DBUS=ON

NATIVE_DEV_DEPENDS:=systemd-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
