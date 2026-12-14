include $(TOPDIR)/rules.mk

PKG_NAME:=krdp
PKG_VERSION:=6.8.4
PKG_RELEASE:=3
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=bbfe6ed90ebb405d5a0d46e01b4cbd198af9c286dfc98b3b93c97ba2982bfd47
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=KRdp Remote Desktop Server
KF6_DEPENDS:=+qt6base-core +qt6base-concurrent +qt6quick +qt6base-gui +qt6base-network +qt6base-dbus +qt6waylandclient +kf6-kconfig +kf6-kdbusaddons +kf6-kcmutils +kf6-ki18n +kf6-kcoreaddons +kf6-kstatusnotifieritem +kf6-kcrash +kf6-kguiaddons +kirigami-addons +libfreerdp3 +libwinpr3 +kpipewire +libxkbcommon +qtkeychain-qt6 +libpam +libei +libsystemd +pipewire
KF6_CMAKE_OPTIONS:=-DBUILD_EXAMPLES=OFF

NATIVE_DEV_DEPENDS:=kf6-kcmutils-dev kf6-kcoreaddons-dev kf6-kcrash-dev kf6-kdbusaddons-dev \
	kf6-kguiaddons-dev kf6-ki18n-dev kf6-kstatusnotifieritem-dev kirigami-addons-dev kpipewire-dev \
	libfreerdp3-dev libpam-dev libpipewire-dev libxkbcommon-dev plasma-wayland-protocols-dev qt6quick-dev \
	qt6waylandclient-dev systemd-dev \
	kf6-kwindowsystem-dev \
	kf6-karchive-dev kf6-kcodecs-dev kf6-kcolorscheme-dev kf6-kconfigwidgets-dev \
	kf6-kglobalaccel-dev kf6-kiconthemes-dev kf6-kitemviews-dev kf6-kwidgetsaddons-dev \
	kf6-kxmlgui-dev
NATIVE_TOOL_DEPENDS:=kf6-kconfig-dev

NATIVE_DEV_DEPENDS+=libei-dev qtkeychain-qt6-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
