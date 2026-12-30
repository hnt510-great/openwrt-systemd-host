#
# Copyright (C) 2008-2010 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=swconfig
PKG_RELEASE:=12

PKG_MAINTAINER:=Felix Fietkau <nbd@nbd.name>
PKG_LICENSE:=GPL-2.0

PKG_BUILD_FLAGS:=lto

NATIVE_DEV_DEPENDS:=linux-uapi-headers libnl-tiny-dev libuci-dev libubox-dev
LINUX_TOOLS_NEED_HEADERS:=1
include $(TOPDIR)/package/devel/linux-tools.mk

include $(INCLUDE_DIR)/package.mk

define Package/swconfig
  SECTION:=base
  CATEGORY:=Base system
  DEPENDS:=+libuci +libnl-tiny
  TITLE:=Switch configuration utility
endef

define Build/Configure
	$(NATIVE_PKG_RUN) --script 'mkdir -p linux && cp $(LINUX_TOOLS_HEADERS)/include/uapi/linux/switch.h linux/'
endef

NATIVE_EXTRA_CFLAGS += -D_GNU_SOURCE -I. -I/usr/include/libnl-tiny
NATIVE_MAKE_FLAGS += RANLIB=ranlib LIBS="-lnl-tiny -lm -luci -lubox"

define Package/libsw-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=swconfig development files
  DEPENDS:=+swconfig +libnl-tiny-dev +libuci-dev +libubox-dev
endef

define Package/libsw-dev/install
	$(INSTALL_DIR) $(1)/usr/include
	$(CP) $(PKG_BUILD_DIR)/swlib.h $(1)/usr/include/

	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_BUILD_DIR)/libsw.a $(1)/usr/lib/
endef

define Package/swconfig/install
	$(INSTALL_DIR) $(1)/sbin $(1)/lib/network
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/swconfig $(1)/sbin/swconfig
	$(INSTALL_DATA) ./files/switch.sh $(1)/lib/network/
endef

$(eval $(call BuildPackage,swconfig))
$(eval $(call BuildPackage,libsw-dev))
