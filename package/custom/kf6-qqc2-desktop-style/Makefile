include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-qqc2-desktop-style
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=qqc2-desktop-style-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=5624e9c7c5f6d42bc9fe156566b54c03bc055c9e75b486dd03e499d28566b914
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=QQC2 Desktop Style
KF6_DEPENDS:=+qt6base-gui +qt6base-widgets +qt6quick +qt6quick-controls2 +kf6-kcolorscheme +kf6-kconfig +kf6-kiconthemes +kf6-kirigami +kf6-sonnet

NATIVE_DEV_DEPENDS:=kf6-kcolorscheme-dev kf6-kconfig-dev kf6-kiconthemes-dev kf6-kirigami-dev \
	kf6-sonnet-dev qt6quick-dev \
	kf6-kguiaddons-dev kf6-ki18n-dev \
	kf6-karchive-dev kf6-kwidgetsaddons-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
