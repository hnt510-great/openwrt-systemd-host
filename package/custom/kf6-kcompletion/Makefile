include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kcompletion
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kcompletion-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=852e5b5f42f3e3d4142e59bae9793499a64d4f4b0060b4b48654ace924984bae
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Completion
KF6_DEPENDS:=+qt6base-widgets +kf6-kcodecs +kf6-kconfig +kf6-kwidgetsaddons

NATIVE_DEV_DEPENDS:=kf6-kcodecs-dev kf6-kconfig-dev kf6-kwidgetsaddons-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
