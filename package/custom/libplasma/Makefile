include $(TOPDIR)/rules.mk

PKG_NAME:=libplasma
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=2d935997e8475a825b7e47f48dfe47eee82e097c56f28e970951d46eb3e96254
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=libplasma
KF6_DEPENDS:=+qt6base-gui +qt6base-dbus +qt65compat +qt6svg +qt6quick +qt6quick-controls2 +qt6waylandclient +libwayland +kf6-kconfig +kf6-kcoreaddons +kf6-kglobalaccel +kf6-kguiaddons +kf6-ki18n +kf6-kiconthemes +kf6-kio +kf6-kwindowsystem +kf6-knotifications +kf6-kpackage +kf6-kirigami +kf6-ksvg +kf6-kcolorscheme +kf6-kdbusaddons +plasma-activities

NATIVE_DEV_DEPENDS:=kf6-kcolorscheme-dev kf6-kconfig-dev kf6-kcoreaddons-dev kf6-kdbusaddons-dev \
	kf6-kglobalaccel-dev kf6-kguiaddons-dev kf6-ki18n-dev kf6-kiconthemes-dev kf6-kio-dev kf6-kirigami-dev \
	kf6-knotifications-dev kf6-kpackage-dev kf6-ksvg-dev kf6-kwindowsystem-dev libwayland-dev \
	plasma-activities-dev plasma-wayland-protocols-dev qt6quick-dev qt6shadertools-dev qt6svg-dev \
	qt65compat-dev qt6waylandclient-dev wayland-protocols-dev \
	kf6-karchive-dev kf6-kwidgetsaddons-dev \
	kf6-kbookmarks-dev kf6-kcodecs-dev kf6-kcompletion-dev kf6-kcrash-dev kf6-kitemviews-dev \
	kf6-kjobwidgets-dev kf6-kservice-dev kf6-solid-dev
NATIVE_TOOL_DEPENDS:=wayland-scanner

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
