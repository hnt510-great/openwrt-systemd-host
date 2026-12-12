include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kcmutils
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kcmutils-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=49772d52e36318d9de8a65eab3f55da13d49f2371cd527ef7278bbd8a493ba38
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.0-or-later LGPL-3.0-only

KF6_TITLE:=KCM Utilities
KF6_DEPENDS:=+qt6base-dbus +qt6quick-widgets +kf6-kconfigwidgets \
	+kf6-kcoreaddons +kf6-kguiaddons +kf6-ki18n +kf6-kio +kf6-kirigami \
	+kf6-kitemviews +kf6-kwidgetsaddons +kf6-kxmlgui

NATIVE_DEV_DEPENDS:=kf6-kconfigwidgets-dev kf6-kcoreaddons-dev kf6-kguiaddons-dev kf6-ki18n-dev \
	kf6-kio-dev kf6-kirigami-dev kf6-kitemviews-dev kf6-kwidgetsaddons-dev kf6-kxmlgui-dev qt6quick-dev \
	kf6-kcodecs-dev kf6-kcolorscheme-dev kf6-kconfig-dev \
	kf6-karchive-dev kf6-kbookmarks-dev kf6-kcompletion-dev kf6-kcrash-dev kf6-kdbusaddons-dev \
	kf6-kglobalaccel-dev kf6-kiconthemes-dev kf6-kjobwidgets-dev kf6-kservice-dev \
	kf6-kwindowsystem-dev kf6-solid-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
