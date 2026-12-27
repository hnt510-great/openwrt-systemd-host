include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kdeclarative
PKG_VERSION:=6.33.0
PKG_RELEASE:=2
PKG_SOURCE:=kdeclarative-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=c563595255ad2625d60f686c72b73c8b9c91eff6ff66c0b78f7fca4dfdb103b8
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KDeclarative
KF6_DEPENDS:=+qt6base-gui +qt6base-widgets +qt6quick +kf6-kconfig +kf6-kglobalaccel +kf6-kguiaddons +kf6-ki18n +kf6-kwidgetsaddons

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kglobalaccel-dev kf6-kguiaddons-dev kf6-ki18n-dev \
	kf6-kwidgetsaddons-dev qt6quick-dev qt6shadertools-dev
NATIVE_TOOL_DEPENDS:=qt6shadertools-dev spirv-tools

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
