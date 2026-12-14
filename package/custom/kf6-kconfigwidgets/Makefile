include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kconfigwidgets
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kconfigwidgets-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=d246dcbace007223a10714db6f21a41c08ea6c5cb1254cc4b434c20495893bea
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Config Widgets
KF6_DEPENDS:=+qt6base-widgets +qt6base-dbus +kf6-kcoreaddons +kf6-kcodecs \
	+kf6-kconfig +kf6-kguiaddons +kf6-ki18n +kf6-kwidgetsaddons +kf6-kcolorscheme
KF6_CMAKE_OPTIONS:=-DUSE_DBUS=ON

NATIVE_DEV_DEPENDS:=kf6-kcodecs-dev kf6-kcolorscheme-dev kf6-kconfig-dev kf6-kcoreaddons-dev \
	kf6-kguiaddons-dev kf6-ki18n-dev kf6-kwidgetsaddons-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
