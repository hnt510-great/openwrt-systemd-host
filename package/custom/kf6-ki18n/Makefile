include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-ki18n
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=ki18n-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=fcf97b077d407a0bdc1158412f4a03f91fb4b823e3fe408f6d9814f5597e0fd3
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=I18n
KF6_DEPENDS:=+qt6base-core +qt6base-widgets +qt6quick +iso-codes
# KNewStuff's widgets link KF6::I18nQml.
KF6_CMAKE_OPTIONS:=-DBUILD_WITH_QML=ON

NATIVE_DEV_DEPENDS:=qt6quick-dev
NATIVE_TOOL_DEPENDS:=gettext-tools

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
