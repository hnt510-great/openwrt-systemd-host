include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kservice
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kservice-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=193c2c8840c6384e7d947dff473a8f7e5a681b2b8484e72182d7705758198104
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Service
KF6_DEPENDS:=+qt6base-xml +kf6-kconfig +kf6-kcoreaddons +kf6-ki18n

# KService's CMakeLists rejects an in-source build, which is how OpenWrt
# normally drives CMake; give it a separate build subdirectory.
CMAKE_BINARY_SUBDIR:=build

NATIVE_DEV_DEPENDS:=kf6-kconfig-dev kf6-kcoreaddons-dev kf6-ki18n-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
