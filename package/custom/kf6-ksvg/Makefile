include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-ksvg
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=ksvg-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=464193c28bcb92a575441eff1d6c7a942b3514d44b381161456bb0dd217398e3
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KSvg
KF6_DEPENDS:=+qt6base-gui +qt6svg +qt6quick +kf6-karchive +kf6-kcolorscheme +kf6-kconfig +kf6-kcoreaddons +kf6-kguiaddons +kf6-kirigami

NATIVE_DEV_DEPENDS:=kf6-karchive-dev kf6-kcolorscheme-dev kf6-kconfig-dev kf6-kcoreaddons-dev \
	kf6-kguiaddons-dev kf6-kirigami-dev qt6quick-dev qt6shadertools-dev qt6svg-dev \
	kf6-ki18n-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
