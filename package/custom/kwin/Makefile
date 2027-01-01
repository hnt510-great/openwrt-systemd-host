include $(TOPDIR)/rules.mk

PKG_NAME:=kwin
PKG_VERSION:=6.8.4
PKG_RELEASE:=2
# Preserve the rcc resource date of 0e2aa56266 across the build-order fix.
PKG_SOURCE_DATE_EPOCH/6.8.4-r2:=1798567572
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=f5aab060c861f0961b747585da631d7bd781052d5096335af2afbec535daad2b
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

# QWindowSystemInterface tablet events use the private Qt GUI ABI.
PKG_PREPARE_CONTENT_HASH:=1
PKG_FILE_DEPENDS+=$(PKG_INFO_DIR)/qt6base-dev.dev-hash

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=KWin Wayland compositor
KF6_DEPENDS:=+qt6base-concurrent +qt6base-core +qt65compat +qt6base-dbus +qt6quick +qt6waylandclient +qt6base-widgets +qt6svg +qt6tools +kpipewire +kf6-kauth +kf6-kcolorscheme +kf6-kconfig +kf6-kcoreaddons +kf6-kcrash +kf6-kdbusaddons +kf6-kglobalaccel +kf6-kguiaddons +kf6-ki18n +kf6-kidletime +kf6-kpackage +kf6-kservice +kf6-ksvg +kf6-kwidgetsaddons +kf6-kwindowsystem +kf6-kdeclarative +kf6-kcmutils +kf6-knewstuff +kf6-kxmlgui +kf6-krunner +kf6-kirigami +kf6-knotifications +knighttime +kwayland +libcap +plasma-activities +libplasma +kdecoration +breeze +aurorae +kglobalacceld +kscreenlocker +libmesa +libepoxy +vulkan-loader +libwayland +libxkbcommon +libxkbcommon-x11 +libcanberra +libX11 +libxcb +libxcb-cursor +libxcb-keysyms +libxcb-wm +libxcb-util +xwayland +libinput +libei +libudev-systemd +libdrm +liblcms2 +pciids +pnpids +usbids +libxcvt +libdisplay-info +pipewire +libevdev +libsystemd
KF6_CMAKE_OPTIONS:=-DKWIN_BUILD_X11=ON -DCMAKE_DISABLE_FIND_PACKAGE_KF6DocTools=ON -DCMAKE_DISABLE_FIND_PACKAGE_QAccessibilityClient6=ON

NATIVE_DEV_DEPENDS:=aurorae-dev breeze-dev hwdata-dev kdecoration-dev kf6-kauth-dev kf6-kcmutils-dev \
	kf6-kcolorscheme-dev kf6-kcoreaddons-dev kf6-kcrash-dev kf6-kdbusaddons-dev kf6-kdeclarative-dev \
	kf6-kglobalaccel-dev kf6-kguiaddons-dev kf6-ki18n-dev kf6-kidletime-dev kf6-kirigami-dev \
	kf6-knewstuff-dev kf6-knotifications-dev kf6-kpackage-dev kf6-krunner-dev kf6-kservice-dev kf6-ksvg-dev \
	kf6-kwidgetsaddons-dev kf6-kwindowsystem-dev kf6-kxmlgui-dev kglobalacceld-dev knighttime-dev \
	kpipewire-dev kscreenlocker-dev kwayland-dev libX11-dev libcap-dev libdisplay-info-dev libdrm-dev \
	libepoxy-dev libevdev-dev libinput-dev libmesa-dev libpipewire-dev libplasma-dev libwayland-dev \
	libxcb-cursor-dev libxcb-dev libxcb-keysyms-dev libxcb-util-dev libxcb-wm-dev libxcvt-dev \
	libxkbcommon-dev plasma-activities-dev plasma-wayland-protocols-dev qt6quick-dev qt6svg-dev qt6tools-dev \
	qt6waylandclient-dev systemd-dev vulkan-headers vulkan-loader-dev wayland-protocols-dev xwayland-dev \
	kf6-karchive-dev kf6-kcodecs-dev kf6-kconfigwidgets-dev kf6-kiconthemes-dev kf6-kitemviews-dev \
	kf6-attica-dev
NATIVE_TOOL_DEPENDS:=kf6-kconfig-dev libcap-bin wayland-scanner

NATIVE_DEV_DEPENDS+=liblcms2-dev libei-dev libcanberra-dev libXi-dev
KF6_DEPENDS+=+libXi

NATIVE_DEV_DEPENDS+=qt65compat-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
