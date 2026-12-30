#
# Copyright (C) 2007-2014 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=argp-standalone
PKG_VERSION:=1.3
PKG_RELEASE:=2

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://www.lysator.liu.se/~nisse/misc/
PKG_HASH:=dec79694da1319acd2238ce95df57f3680fea2482096e483323fddf3d818d8be
PKG_MAINTAINER:=Ted Hess <thess@kitschensync.net>

PKG_LICENSE:=LGPL-2.1
PKG_LICENSE_FILES:=Makefile.am

PKG_BUILD_FLAGS:=no-lto

include $(INCLUDE_DIR)/package.mk
ifneq ($(NATIVE_BUILD),1)
include $(INCLUDE_DIR)/host-build.mk
endif

define Package/argp-standalone
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=Hierarchial argument parsing broken out from glibc
  URL:=https://www.lysator.liu.se/~nisse/misc/
endef

define Package/argp-standalone/description
  GNU libc hierarchial argument parsing library broken out from glibc.
endef

NATIVE_EXTRA_CFLAGS += -fPIC -std=gnu89

# glibc owns the system argp.h. Keep the standalone API opt-in.
define Package/argp-standalone/install
	$(INSTALL_DIR) $(1)/usr/include/argp-standalone $(1)/usr/lib
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/argp.h $(1)/usr/include/argp-standalone/
	$(CP) $(PKG_BUILD_DIR)/libargp.a $(1)/usr/lib/
endef

ifneq ($(NATIVE_BUILD),1)
HOST_MAKE_FLAGS += CFLAGS="$(HOST_CFLAGS) $(FPIC) -std=gnu89"

define Host/Install
	$(INSTALL_DIR) $(1)/include
	$(CP)   $(HOST_BUILD_DIR)/argp.h \
		$(1)/include/
	$(INSTALL_DIR) $(1)/lib
	$(CP)   $(HOST_BUILD_DIR)/libargp.a \
		$(1)/lib/
endef

$(eval $(call HostBuild))
endif

$(eval $(call BuildPackage,argp-standalone))
