include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kpty
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kpty-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=1c444a01dbfad70f8ad8ebc016ea1fe53b1fc90c7447a7825186d25e61ce188e
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=PTY
KF6_DEPENDS:=+qt6base-core +kf6-kcoreaddons +kf6-ki18n +libutempter
# KPty records sessions through the setgid utempter helper at this path.
KF6_CMAKE_OPTIONS:=-DUTEMPTER_EXECUTABLE=/usr/lib/utempter/utempter

NATIVE_DEV_DEPENDS:=kf6-kcoreaddons-dev kf6-ki18n-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
