include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kauth
PKG_VERSION:=6.33.0
PKG_RELEASE:=2
PKG_SOURCE:=kauth-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=bdef2e3f79429fd9003b06c186c778c1b686a3e93208556c9aa308f5ed371a81
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KAuth
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-dbus +kf6-kcoreaddons +kf6-kwindowsystem +polkit-qt6
KF6_CMAKE_OPTIONS:=-DKAUTH_BACKEND_NAME=POLKITQT6-1 \
	-DCMAKE_REQUIRE_FIND_PACKAGE_PolkitQt6-1=ON

NATIVE_DEV_DEPENDS:=kf6-kcoreaddons-dev kf6-kwindowsystem-dev polkit-qt6-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
