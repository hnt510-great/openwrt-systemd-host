#
# Copyright (C) 2014 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=nettle
PKG_VERSION:=3.10.2
PKG_RELEASE:=1
PKG_BUILD_FLAGS:=no-mips16

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=@GNU/nettle
PKG_HASH:=fe9ff51cb1f2abb5e65a6b8c10a92da0ab5ab6eaf26e7fc2b675c45f1fb519b5

PKG_LICENSE:=GPL-2.0-or-later
PKG_LICENSE_FILES:=	COPYING.LESSERv3 \
			COPYINGv2 \
			COPYINGv3
PKG_CPE_ID:=cpe:/a:nettle_project:nettle
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1

PKG_CONFIG_DEPENDS := CONFIG_LIBNETTLE_MINI

include $(INCLUDE_DIR)/package.mk

define Package/libnettle
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=GNU crypto library
  URL:=https://www.lysator.liu.se/~nisse/nettle/
  DEPENDS+= +!LIBNETTLE_MINI:libgmp
  ABI_VERSION:=8
endef

define Package/libnettle-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=GNU crypto library (development files)
  URL:=https://www.lysator.liu.se/~nisse/nettle/
  DEPENDS:=+libnettle +!LIBNETTLE_MINI:libgmp-dev
endef

define Package/libnettle/config
	source "$(SOURCE)/Config.in"
endef

NATIVE_DEV_DEPENDS:=!LIBNETTLE_MINI:libgmp-dev

NATIVE_CONFIGURE_ARGS += \
	--enable-shared \
	--disable-static \
	--enable-fat \
	--disable-openssl \
	--disable-documentation \
	$(if $(CONFIG_LIBNETTLE_MINI),--enable-mini-gmp,--disable-mini-gmp)

define Package/libnettle/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libnettle.so.* $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libhogweed.so.* $(1)/usr/lib/
endef

define Package/libnettle-dev/install
	$(INSTALL_DIR) $(1)/usr/include/nettle $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/nettle/*.h $(1)/usr/include/nettle/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libnettle.so $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libhogweed.so $(1)/usr/lib/
	$(INSTALL_DATA) \
		$(PKG_INSTALL_DIR)/usr/lib/pkgconfig/nettle.pc \
		$(PKG_INSTALL_DIR)/usr/lib/pkgconfig/hogweed.pc \
		$(1)/usr/lib/pkgconfig/
endef

$(eval $(call BuildPackage,libnettle))
$(eval $(call BuildPackage,libnettle-dev))
