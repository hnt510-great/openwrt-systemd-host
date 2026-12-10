include $(TOPDIR)/rules.mk

PKG_NAME:=kglobalacceld
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=da2fe2a661c4e113ccdb9bdd322a9097f1827909f8fc79d8e879dea817846e57
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=KGlobalAccelD
KF6_DEPENDS:=+qt6base-gui +qt6base-dbus +kf6-kconfig +kf6-kcoreaddons +kf6-kglobalaccel +kf6-kservice +kf6-kio +kf6-kjobwidgets

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kcoreaddons-dev kf6-kglobalaccel-dev kf6-kio-dev \
	kf6-kjobwidgets-dev kf6-kservice-dev \
	kf6-karchive-dev kf6-kbookmarks-dev kf6-kcodecs-dev kf6-kcolorscheme-dev kf6-kcompletion-dev \
	kf6-kcrash-dev kf6-kdbusaddons-dev kf6-kguiaddons-dev kf6-ki18n-dev kf6-kiconthemes-dev \
	kf6-kitemviews-dev kf6-kwidgetsaddons-dev kf6-kwindowsystem-dev kf6-solid-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
