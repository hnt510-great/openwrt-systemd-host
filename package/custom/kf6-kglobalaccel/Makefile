include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kglobalaccel
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kglobalaccel-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=dad730e76469485e4137ce57ca4f6b9868fd2dfa0be841792b5d85495930d283
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Global Accel
KF6_DEPENDS:=+qt6base-dbus +qt6base-gui +qt6base-widgets +kf6-kconfig \
	+kf6-kcoreaddons +kf6-kdbusaddons +kf6-kwindowsystem

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kcoreaddons-dev kf6-kdbusaddons-dev kf6-kwindowsystem-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
