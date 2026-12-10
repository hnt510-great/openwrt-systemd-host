#
# Copyright (C) 2023 Jeffery To
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=mpfr
PKG_VERSION:=4.2.2
PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),1)

PKG_SOURCE_URL:=@GNU/mpfr https://www.mpfr.org/mpfr-$(PKG_VERSION)
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_HASH:=b67ba0383ef7e8a8563734e2e889ef5ec3c3b898a01d00fa0a6869ad81c6ce01

PKG_LICENSE:=LGPL-3.0-or-later
PKG_LICENSE_FILES:=COPYING.LESSER
PKG_MAINTAINER:=Jeffery To <jeffery.to@gmail.com>
PKG_CPE_ID:=cpe:/a:mpfr:gnu_mpfr

PKG_BUILD_PARALLEL:=1
PKG_INSTALL:=1

include $(INCLUDE_DIR)/package.mk

define Package/libmpfr
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=GNU MPFR library
  URL:=https://www.mpfr.org/
  DEPENDS:=+libgmp
  ABI_VERSION:=6
endef

define Package/libmpfr-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for the GNU MPFR library
  URL:=https://www.mpfr.org/
  DEPENDS:=+libmpfr +libgmp-dev
  EXTRA_DEPENDS:=libmpfr6 (=$(PKG_VERSION)-r$(PKG_RELEASE))
endef

NATIVE_DEV_DEPENDS:=libgmp-dev
NATIVE_CONFIGURE_ARGS += \
	--enable-shared \
	--disable-static \
	--enable-thread-safe

define Package/libmpfr/description
MPFR is a portable library written in C for arbitrary precision
arithmetic on floating-point numbers. It is based on the GNU MP library.
It aims to provide a class of floating-point numbers with precise
semantics.
endef

CONFIGURE_ARGS += \
	--enable-thread-safe

define Package/libmpfr/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libmpfr.so.* $(1)/usr/lib/
endef

define Package/libmpfr-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/mpf*.h $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libmpfr.so $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/mpfr.pc $(1)/usr/lib/pkgconfig/
endef

$(eval $(call BuildPackage,libmpfr))
$(eval $(call BuildPackage,libmpfr-dev))
