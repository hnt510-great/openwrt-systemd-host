include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kconfig
PKG_VERSION:=6.32.0
PKG_RELEASE:=1
PKG_SOURCE:=kconfig-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.32/
PKG_HASH:=5ec91eeb6b02db8a8c2e31e3ffdd85165bfa815729a45ca11922369098fd3fcf
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Config
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-xml +qt6base-dbus +qt6base-opengl +qt6quick
KF6_CMAKE_OPTIONS:=-DKCONFIG_USE_QML=ON -DUSE_DBUS=ON

NATIVE_DEV_DEPENDS:=qt6quick-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
