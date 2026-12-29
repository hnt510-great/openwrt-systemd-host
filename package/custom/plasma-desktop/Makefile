include $(TOPDIR)/rules.mk

PKG_NAME:=plasma-desktop
PKG_VERSION:=6.8.4
PKG_RELEASE:=2
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=b97fd9e0d7dc188b3f1f52bc09ac2896d07c0f69dfe445789fae29ffce83b910
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Plasma Desktop
KF6_DEPENDS:=+qt6quick +qt6quick-widgets +qt6base-dbus +qt6base-widgets +qt6svg +qt6base-concurrent +qt65compat +qt6base-sql +qt6waylandclient +kf6-kauth +kf6-kcrash +kf6-kconfig +kf6-ki18n +kf6-kcmutils +kf6-knewstuff +kf6-kio +kf6-knotifications +kf6-knotifyconfig +kf6-attica +kf6-krunner +kf6-kglobalaccel +kf6-kcoreaddons +kf6-kguiaddons +kf6-kdbusaddons +kf6-kwidgetsaddons +kf6-kcodecs +kf6-sonnet +kf6-kpackage +kf6-kiconthemes +kf6-kxmlgui +kf6-ksvg +kf6-kirigami +kirigami-addons +kf6-qqc2-desktop-style +kf6-kitemmodels +kf6-kded +plasma5support +libplasma +plasma-activities +plasma-activities-stats +polkit-qt6 +libcanberra +libwayland +plasma-workspace +kwin +kscreenlocker +libksysguard +libX11 +libudev-systemd +libxcb +glib2 +libibus +libwacom +libxkbcommon +libxkbfile
KF6_CMAKE_OPTIONS:=-DBUILD_DOC=OFF -DCMAKE_DISABLE_FIND_PACKAGE_KF6DocTools=ON -DCMAKE_DISABLE_FIND_PACKAGE_AccountsQt6=ON -DCMAKE_DISABLE_FIND_PACKAGE_KAccounts6=ON -DCMAKE_DISABLE_FIND_PACKAGE_KF6Baloo=ON -DCMAKE_DISABLE_FIND_PACKAGE_PackageKitQt6=ON -DCMAKE_DISABLE_FIND_PACKAGE_SDL2=ON

NATIVE_DEV_DEPENDS:=glib2-dev kf6-attica-dev kf6-kauth-dev kf6-kcmutils-dev kf6-kcodecs-dev \
	kf6-kcoreaddons-dev kf6-kcrash-dev kf6-kdbusaddons-dev kf6-kded-dev kf6-kglobalaccel-dev \
	kf6-kguiaddons-dev kf6-ki18n-dev kf6-kiconthemes-dev kf6-kio-dev kf6-kirigami-dev kf6-kitemmodels-dev \
	kf6-knewstuff-dev kf6-knotifications-dev kf6-knotifyconfig-dev kf6-kpackage-dev kf6-krunner-dev \
	kf6-ksvg-dev kf6-kwidgetsaddons-dev kf6-kxmlgui-dev kf6-qqc2-desktop-style-dev kf6-sonnet-dev \
	kirigami-addons-dev kscreenlocker-dev kwin-dev libX11-dev libksysguard-dev libplasma-dev libwacom-dev \
	libwayland-dev libxcb-dev libxkbcommon-dev libxkbfile-dev plasma-activities-dev \
	plasma-activities-stats-dev plasma-workspace-dev plasma5support-dev qt6quick-dev qt6shadertools-dev \
	qt6svg-dev qt6waylandclient-dev systemd-dev wayland-protocols-dev \
	kf6-karchive-dev kf6-kcolorscheme-dev \
	kf6-kbookmarks-dev kf6-kcompletion-dev kf6-kconfigwidgets-dev kf6-kitemviews-dev \
	kf6-kjobwidgets-dev kf6-kservice-dev kf6-kwindowsystem-dev kf6-solid-dev
NATIVE_TOOL_DEPENDS:=kf6-kconfig-dev qt6shadertools-dev spirv-tools wayland-scanner

NATIVE_DEV_DEPENDS+=libcanberra-dev libibus-dev polkit-qt6-dev qt65compat-dev xkeyboard-config-dev

KF6_RUNTIME_ONLY:=1
include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
