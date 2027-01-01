include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-syntax-highlighting
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
# Keep rcc's resource date from 653bc09a8b when fixing the generation order.
PKG_SOURCE_DATE_EPOCH/6.33.0-r1:=1797042761
PKG_SOURCE:=syntax-highlighting-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=1bfcf28c6a6b9db5258dca807f0ba927cfc87701ca5df40c307196822ba6e4de
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Syntax Highlighting
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-opengl +qt6quick
KF6_CMAKE_OPTIONS:=-DKSYNTAXHIGHLIGHTING_USE_GUI=ON

NATIVE_DEV_DEPENDS:=qt6quick-dev
# generate_jinja.py enumerates a set for the qrc file. Keep rcc's resource
# order reproducible across fresh configurations and incremental builds.
NATIVE_EXTRA_ENV+=PYTHONHASHSEED=0

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
