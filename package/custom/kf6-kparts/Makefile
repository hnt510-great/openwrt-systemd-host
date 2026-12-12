include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kparts
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kparts-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=f274113cda71d16c598b53e8d0a0ab5cb0d88c6497719bb32b4182c4ceca9864
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Parts
KF6_DEPENDS:=+qt6base-widgets +qt6base-xml +kf6-kconfig +kf6-kcoreaddons \
	+kf6-ki18n +kf6-kio +kf6-kjobwidgets +kf6-kservice +kf6-kwidgetsaddons \
	+kf6-kxmlgui

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kcoreaddons-dev kf6-ki18n-dev kf6-kio-dev kf6-kjobwidgets-dev \
	kf6-kservice-dev kf6-kwidgetsaddons-dev kf6-kxmlgui-dev \
	kf6-karchive-dev kf6-kbookmarks-dev kf6-kcodecs-dev kf6-kcolorscheme-dev kf6-kcompletion-dev \
	kf6-kconfigwidgets-dev kf6-kcrash-dev kf6-kdbusaddons-dev kf6-kglobalaccel-dev \
	kf6-kguiaddons-dev kf6-kiconthemes-dev kf6-kitemviews-dev kf6-kwindowsystem-dev kf6-solid-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
