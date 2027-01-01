include $(TOPDIR)/rules.mk

PKG_NAME:=xdg-desktop-portal-kde
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=e3eb79c27aee104ae8e69bca5f1e1e0265b32803051b1947d7352b412f4e23d4
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=KDE XDG Desktop Portal backend
KF6_DEPENDS:=+qt6base-core +qt6base-concurrent +qt6base-dbus +qt6base-printsupport +qt6quick-widgets +qt6base-widgets +qt6waylandclient +qt6quick +qt6quick-controls2 +kf6-kcoreaddons +kf6-kconfig +kf6-ki18n +kf6-kglobalaccel +kf6-kio +kf6-kirigami +kf6-knotifications +kf6-kservice +kf6-kwidgetsaddons +kf6-kwindowsystem +kf6-kiconthemes +kf6-kstatusnotifieritem +kf6-kcrash +kwayland +kpipewire +libwayland +libxkbcommon +pipewire +xdg-desktop-portal

NATIVE_DEV_DEPENDS:=kf6-kcoreaddons-dev kf6-kcrash-dev kf6-kglobalaccel-dev kf6-ki18n-dev \
	kf6-kiconthemes-dev kf6-kio-dev kf6-kirigami-dev kf6-knotifications-dev kf6-kservice-dev \
	kf6-kstatusnotifieritem-dev kf6-kwidgetsaddons-dev kf6-kwindowsystem-dev kpipewire-dev kwayland-dev \
	libpipewire-dev libwayland-dev libxkbcommon-dev plasma-wayland-protocols-dev qt6quick-dev \
	qt6waylandclient-dev wayland-protocols-dev xdg-desktop-portal-dev \
	kf6-karchive-dev kf6-kcolorscheme-dev kf6-kguiaddons-dev \
	kf6-kbookmarks-dev kf6-kcodecs-dev kf6-kcompletion-dev kf6-kdbusaddons-dev kf6-kitemviews-dev \
	kf6-kjobwidgets-dev kf6-solid-dev
NATIVE_TOOL_DEPENDS:=kf6-kconfig-dev wayland-scanner

KF6_RUNTIME_ONLY:=1
# Keep the published -dev description and rcc date for this release.
ifeq ($(PKG_VERSION)-r$(PKG_RELEASE),6.8.4-r1)
  Package/$(PKG_NAME)-dev/description:=$(KF6_PACKAGE_TITLE) development files
  PKG_SOURCE_DATE_EPOCH/6.8.4-r1:=1798567572
endif
include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
