include $(TOPDIR)/rules.mk

PKG_NAME:=milou
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=92234f562f60a3020689ed23304efd9946fa0e44de5606c83051b5f5b76e0f17
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=Milou search
KF6_DEPENDS:=+qt6quick +qt6base-widgets +kf6-ki18n +kf6-krunner +kf6-ksvg +kf6-kconfig +libplasma

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-ki18n-dev kf6-krunner-dev kf6-ksvg-dev libplasma-dev qt6quick-dev \
	kf6-kcoreaddons-dev kf6-kirigami-dev kf6-kpackage-dev kf6-kwindowsystem-dev

KF6_RUNTIME_ONLY:=1
# Keep the published -dev description and rcc date for this release.
ifeq ($(PKG_VERSION)-r$(PKG_RELEASE),6.8.4-r1)
  Package/$(PKG_NAME)-dev/description:=$(KF6_PACKAGE_TITLE) development files
  PKG_SOURCE_DATE_EPOCH/6.8.4-r1:=1798567572
endif
include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
