include $(TOPDIR)/rules.mk

PKG_NAME:=kpipewire
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=46ac2f7ddb4e2b4ea7580174cc52341b0702904a4e40edfc6e3aad5d859f52ce
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=KPipeWire
KF6_DEPENDS:=+qt6base-dbus +qt6base-opengl +qt6quick +kf6-ki18n +kf6-kcoreaddons +libmesa +libepoxy +libdrm +pipewire +libffmpeg +libva

NATIVE_DEV_DEPENDS:=kf6-kcoreaddons-dev kf6-ki18n-dev libdrm-dev libepoxy-dev libffmpeg-dev libmesa-dev \
	libpipewire-dev libva-dev plasma-wayland-protocols-dev qt6quick-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
