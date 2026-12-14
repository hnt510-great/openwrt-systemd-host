#
# Copyright (C) 2006 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=libtool
PKG_VERSION:=2.6.2
PKG_RELEASE:=1
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
PKG_BUILD_DEPENDS:=perl

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=@GNU/libtool
PKG_HASH:=2ef1067c16c97db930fd740cc9bc3d3ba9a583804ae5ac42cc3e8719e49e191e

PKG_LICENSE:=GPL-2.0+
PKG_LICENSE_FILES:=COPYING
PKG_CPE_ID:=cpe:/a:gnu:libtool

include $(INCLUDE_DIR)/package.mk

define Package/libtool
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=GNU libtool generic library support script
  URL:=https://www.gnu.org/software/libtool/
  DEPENDS:=+m4 +bash +coreutils +sed +grep +autoconf +automake
endef

define Package/libltdl
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=A generic dynamic object loading library
  URL:=https://www.gnu.org/software/libtool/
  ABI_VERSION:=7
endef

define Package/libltdl-dev
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=A generic dynamic object loading library (development files)
  URL:=https://www.gnu.org/software/libtool/
  DEPENDS:=+libltdl
endef

NATIVE_TOOL_DEPENDS:=perl
NATIVE_CONFIGURE_ARGS += \
	--enable-shared \
	--disable-static \
	--enable-ltdl-install

define Package/libtool/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/usr/share/aclocal $(1)/usr/share/libtool
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/libtool $(PKG_INSTALL_DIR)/usr/bin/libtoolize $(1)/usr/bin/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/aclocal/*.m4 $(1)/usr/share/aclocal/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/libtool/* $(1)/usr/share/libtool/
endef

define Package/libltdl/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libltdl.so.* $(1)/usr/lib/
endef

define Package/libltdl-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/include/ltdl.h $(PKG_INSTALL_DIR)/usr/include/libltdl $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libltdl.so $(1)/usr/lib/
endef

$(eval $(call BuildPackage,libtool))
$(eval $(call BuildPackage,libltdl))
$(eval $(call BuildPackage,libltdl-dev))
