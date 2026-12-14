include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kbookmarks
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kbookmarks-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=a1171e9701ca76d3dbaec9423a602b479527f9801391b45fdb2845a8794ffa32
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Bookmarks
KF6_DEPENDS:=+qt6base-widgets +qt6base-xml +kf6-kconfig +kf6-kcoreaddons \
	+kf6-kwidgetsaddons

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kcoreaddons-dev kf6-kwidgetsaddons-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
