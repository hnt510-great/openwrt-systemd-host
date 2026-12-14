include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kstatusnotifieritem
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kstatusnotifieritem-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=7ba77f0e887f954014569b584d829766fa0692a2b7c6b1bc663f19760fb81c44
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KStatusNotifierItem
KF6_DEPENDS:=+qt6base-gui +qt6base-widgets +qt6base-dbus +kf6-kwindowsystem

NATIVE_DEV_DEPENDS:=kf6-kwindowsystem-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
