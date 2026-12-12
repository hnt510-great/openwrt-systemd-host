include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kdbusaddons
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kdbusaddons-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=6676bfec56e74b0136dd13a1c9f2fc14bfdf22292c3cf02ab59678e4e71a1660
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=DBus Addons
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-dbus

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
