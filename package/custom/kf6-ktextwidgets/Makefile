include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-ktextwidgets
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=ktextwidgets-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=994db7c8c9bce673610fd30ffdf629d2c021f06bf3ee8d4d504c37c5801e18f8
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Text Widgets
KF6_DEPENDS:=+qt6base-widgets +kf6-kcompletion +kf6-kconfig +kf6-ki18n \
	+kf6-kwidgetsaddons +kf6-sonnet +qt6speech

NATIVE_DEV_DEPENDS:=kf6-kcompletion-dev kf6-kconfig-dev kf6-ki18n-dev kf6-kwidgetsaddons-dev \
	kf6-sonnet-dev qt6speech-dev \
	kf6-kcodecs-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
