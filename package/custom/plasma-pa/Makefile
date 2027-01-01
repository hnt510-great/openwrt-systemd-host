include $(TOPDIR)/rules.mk

PKG_NAME:=plasma-pa
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
# Preserve the rcc resource date of 0e2aa56266 across the build-order fix.
PKG_SOURCE_DATE_EPOCH/6.8.4-r1:=1798567572
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=cef2bde2578c11c77fddeab47adb9c1328329aefda5c0974f0aeaab36d5a4ba5
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Plasma Audio Volume Control
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-dbus +qt6quick +qt6base-widgets +kf6-kconfig +kf6-kcoreaddons +kf6-kdeclarative +kf6-kglobalaccel +kf6-kstatusnotifieritem +kf6-ki18n +kf6-kcmutils +kf6-ksvg +kf6-kdbusaddons +kf6-kirigami +kirigami-addons +kf6-kitemmodels +libplasma +libcanberra +pulseaudio-qt +libpulse +libpulse-mainloop-glib +glib2
KF6_CMAKE_OPTIONS:=-DBUILD_DOC=OFF -DCMAKE_DISABLE_FIND_PACKAGE_KF6DocTools=ON

NATIVE_DEV_DEPENDS:=glib2-dev kf6-kcmutils-dev kf6-kcoreaddons-dev kf6-kdbusaddons-dev \
	kf6-kdeclarative-dev kf6-kglobalaccel-dev kf6-ki18n-dev kf6-kirigami-dev kf6-kitemmodels-dev \
	kf6-kstatusnotifieritem-dev kf6-ksvg-dev kirigami-addons-dev libplasma-dev libpulse-dev pulseaudio-qt-dev \
	qt6quick-dev \
	kf6-kpackage-dev kf6-kwindowsystem-dev libcanberra-dev \
	kf6-karchive-dev kf6-kcodecs-dev kf6-kcolorscheme-dev kf6-kconfigwidgets-dev kf6-kguiaddons-dev \
	kf6-kiconthemes-dev kf6-kitemviews-dev kf6-kwidgetsaddons-dev kf6-kxmlgui-dev
NATIVE_TOOL_DEPENDS:=kf6-kconfig-dev

KF6_RUNTIME_ONLY:=1
include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
