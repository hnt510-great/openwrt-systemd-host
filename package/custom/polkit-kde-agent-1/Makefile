include $(TOPDIR)/rules.mk

PKG_NAME:=polkit-kde-agent-1
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=c0a36d7864ce08d8e34f11c910c933afb1f0374e7add85dc6bf1852c1d9277a1
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Polkit KDE Agent
KF6_DEPENDS:=+qt6base-core +qt6base-dbus +qt6base-widgets +qt6quick +kf6-ki18n +kf6-kwindowsystem +kf6-knotifications +kf6-kdbusaddons +kf6-kcoreaddons +kf6-kcrash +kf6-kirigami +polkit-qt6

NATIVE_DEV_DEPENDS:=kf6-kcoreaddons-dev kf6-kcrash-dev kf6-kdbusaddons-dev kf6-ki18n-dev kf6-kirigami-dev \
	kf6-knotifications-dev kf6-kwindowsystem-dev polkit-qt6-dev qt6quick-dev \
	kf6-kconfig-dev

KF6_RUNTIME_ONLY:=1
include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
