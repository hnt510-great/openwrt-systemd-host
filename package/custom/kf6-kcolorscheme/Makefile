include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kcolorscheme
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kcolorscheme-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=211f14bba1a160ace047dbef59561fc230507b843daaa8403d2023c9e3c89f27
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Color Scheme
KF6_DEPENDS:=+qt6base-gui +kf6-kconfig +kf6-kguiaddons +kf6-ki18n

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kguiaddons-dev kf6-ki18n-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
