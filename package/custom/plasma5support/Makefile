include $(TOPDIR)/rules.mk

PKG_NAME:=plasma5support
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=85004fe6883270e3ed319c64671f81f5cb96d6adee6b7ef94f9f5e528ad03a1b
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Plasma5Support
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6quick +qt6base-sql +qt6base-widgets +kf6-kconfig +kf6-kcoreaddons +kf6-kguiaddons +kf6-ki18n +kf6-knotifications +kf6-solid +kf6-kservice +kf6-kidletime +kf6-kio +kf6-kunitconversion +kf6-kholidays +libksysguard +plasma-activities

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kcoreaddons-dev kf6-kguiaddons-dev kf6-kholidays-dev kf6-ki18n-dev \
	kf6-kidletime-dev kf6-kio-dev kf6-knotifications-dev kf6-kservice-dev kf6-kunitconversion-dev \
	kf6-solid-dev libksysguard-dev plasma-activities-dev qt6quick-dev \
	kf6-karchive-dev kf6-kbookmarks-dev kf6-kcodecs-dev kf6-kcolorscheme-dev kf6-kcompletion-dev \
	kf6-kcrash-dev kf6-kdbusaddons-dev kf6-kiconthemes-dev kf6-kitemviews-dev kf6-kjobwidgets-dev \
	kf6-kwidgetsaddons-dev kf6-kwindowsystem-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
