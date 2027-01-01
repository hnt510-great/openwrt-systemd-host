include $(TOPDIR)/rules.mk

PKG_NAME:=kirigami-addons
PKG_VERSION:=1.16.2
PKG_RELEASE:=1
# Preserve the rcc resource date of 19857f41ad across the build-order fix.
PKG_SOURCE_DATE_EPOCH/1.16.2-r1:=1796561280
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/kirigami-addons/
PKG_HASH:=71e5c4dcadfb73547450bae0f8bfe3688832045aa7a84e5b9027fe9d810a9673
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Kirigami Addons
KF6_DEPENDS:=+qt6base-gui +qt6base-widgets +qt6quick +qt6quick-controls2 +qt6svg \
	+kf6-kcolorscheme +kf6-kconfig +kf6-kcoreaddons +kf6-kcrash +kf6-kglobalaccel +kf6-kguiaddons +kf6-ki18n \
	+kf6-kiconthemes +kf6-kirigami

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kcoreaddons-dev kf6-kcrash-dev kf6-kglobalaccel-dev \
	kf6-kguiaddons-dev kf6-ki18n-dev kf6-kiconthemes-dev kf6-kirigami-dev qt6quick-dev qt6shadertools-dev \
	qt6svg-dev \
	kf6-karchive-dev kf6-kcolorscheme-dev kf6-kwidgetsaddons-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
