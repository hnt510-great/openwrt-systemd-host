include $(TOPDIR)/rules.mk

PKG_NAME:=plasma-workspace
PKG_VERSION:=6.8.4
PKG_RELEASE:=3
# Preserve the rcc resource date of 0e2aa56266 across the build-order fix.
PKG_SOURCE_DATE_EPOCH/6.8.4-r3:=1798567572
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=3e2038802b7317ffdd11d43282e92447dd8586bb564561b95e3273879d27f918
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

# AppMenu uses the private QWaylandDisplay input and surface APIs.
PKG_PREPARE_CONTENT_HASH:=1
PKG_FILE_DEPENDS+=$(PKG_INFO_DIR)/qt6waylandclient-dev.dev-hash

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Plasma Workspace
KF6_DEPENDS:=+qt6base-concurrent +qt6base-dbus +qt6location +qt6base-network +qt6positioning +qt6quick +qt6quick-widgets +qt6base-sql +qt6svg +qt6base-widgets +qt6base-printsupport +qt6waylandclient +qcoro6 +kf6-karchive +kf6-kauth +kf6-kcoreaddons +kf6-kcrash +kf6-kdbusaddons +kf6-kdeclarative +kf6-kglobalaccel +kf6-kguiaddons +kf6-kholidays +kf6-ki18n +kf6-kiconthemes +kf6-kidletime +kf6-kitemmodels +kf6-kcmutils +kf6-kded +kf6-kio +kf6-knewstuff +kf6-knotifications +kf6-kpackage +kf6-kparts +kf6-prison +kf6-krunner +kf6-kstatusnotifieritem +kf6-ksvg +kf6-ktexteditor +kf6-ktextwidgets +kf6-kwallet +kf6-kcolorscheme +kf6-kirigami +kirigami-addons +kf6-kquickcharts +kf6-kuserfeedback +libplasma +kwayland +plasma-activities +plasma-activities-stats +libksysguard +libkscreen +layer-shell-qt +kwin +kscreenlocker +knighttime +union +libcanberra +zlib +libfreetype +fontconfig +libX11 +libxcb +libxcb-cursor +libxcb-image +libxcb-util +libwayland +libudev-systemd +polkit-qt6 +icu +pipewire +libdbus +libsystemd +accountsservice +kactivitymanagerd +milou
KF6_CMAKE_OPTIONS:=-DWITH_X11=OFF -DBUILD_xembed-sni-proxy=OFF -DBUILD_GEOTIMEZONED=OFF -DCMAKE_DISABLE_FIND_PACKAGE_KF6DocTools=ON -DCMAKE_DISABLE_FIND_PACKAGE_AppStreamQt=ON -DCMAKE_DISABLE_FIND_PACKAGE_PackageKitQt6=ON -DCMAKE_DISABLE_FIND_PACKAGE_KExiv2Qt6=ON -DCMAKE_DISABLE_FIND_PACKAGE_KF6Baloo=ON -DCMAKE_DISABLE_FIND_PACKAGE_QALCULATE=ON

NATIVE_DEV_DEPENDS:=dbus-dev fontconfig-dev icu-dev kf6-karchive-dev kf6-kauth-dev \
	kf6-kcmutils-dev kf6-kcolorscheme-dev kf6-kcoreaddons-dev kf6-kcrash-dev kf6-kdbusaddons-dev \
	kf6-kdeclarative-dev kf6-kded-dev kf6-kglobalaccel-dev kf6-kguiaddons-dev kf6-kholidays-dev kf6-ki18n-dev \
	kf6-kiconthemes-dev kf6-kidletime-dev kf6-kio-dev kf6-kirigami-dev kf6-kitemmodels-dev kf6-knewstuff-dev \
	kf6-knotifications-dev kf6-kpackage-dev kf6-kparts-dev kf6-kquickcharts-dev kf6-krunner-dev \
	kf6-kstatusnotifieritem-dev kf6-ksvg-dev kf6-ktexteditor-dev kf6-ktextwidgets-dev kf6-kuserfeedback-dev \
	kf6-kwallet-dev kf6-prison-dev kirigami-addons-dev knighttime-dev kscreenlocker-dev kwayland-dev kwin-dev \
	layer-shell-qt-dev libX11-dev libfreetype-dev libkscreen-dev libksysguard-dev libpipewire-dev \
	libplasma-dev libwayland-dev libxcb-cursor-dev libxcb-dev libxcb-image-dev libxcb-util-dev milou \
	plasma-activities-dev plasma-activities-stats-dev plasma-wayland-protocols-dev qt6positioning-dev \
	qt6quick-dev qt6shadertools-dev qt6svg-dev qt6waylandclient-dev systemd-dev union-dev \
	wayland-protocols-dev zlib-dev \
	kf6-kwindowsystem-dev \
	kf6-kcodecs-dev kf6-kcompletion-dev kf6-kwidgetsaddons-dev kf6-sonnet-dev \
	kf6-kbookmarks-dev kf6-kitemviews-dev kf6-kjobwidgets-dev kf6-kservice-dev kf6-solid-dev \
	kf6-kconfigwidgets-dev kf6-kxmlgui-dev \
	kf6-attica-dev
NATIVE_TOOL_DEPENDS:=kf6-kconfig-dev qt6shadertools-dev spirv-tools wayland-scanner

NATIVE_DEV_DEPENDS+=accountsservice-dev kf6-syntax-highlighting-dev libcanberra-dev libqrencode-dev polkit-qt6-dev

NATIVE_DEV_DEPENDS+=qcoro6-dev qt6location-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
