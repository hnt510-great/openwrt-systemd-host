#
# Copyright (C) 2011-2012 Daniel Golle <dgolle@allnet.de>
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=rssileds
PKG_RELEASE:=4
PKG_LICNESE:=GPL-2.0+

NATIVE_DEV_DEPENDS:=libiwinfo-dev libuci-dev libubox-dev libnl-tiny-dev

include $(INCLUDE_DIR)/package.mk

define Package/rssileds
  SECTION:=net
  CATEGORY:=Network
  TITLE:=RSSI real-time LED indicator
  DEPENDS:=+libiwinfo +libnl-tiny +libubox +libuci
  MAINTAINER:=Daniel Golle <daniel@makrotopia.org>
endef

define Package/rssileds/description
  A small process written in C to update the signal-strength indicator LEDs
endef

define Build/Configure
endef

define Build/Compile
	$(NATIVE_PKG_RUN) --script 'gcc $$$${CPPFLAGS-} $$$${CFLAGS-} -Wall -o rssileds rssileds.c $$$${LDFLAGS-} -liwinfo -luci -lubox -lnl-tiny'
endef

define Package/rssileds/install
	$(INSTALL_DIR) $(1)/etc/init.d
	$(INSTALL_BIN) ./files/rssileds.init $(1)/etc/init.d/rssileds
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/rssileds $(1)/usr/sbin/
	$(INSTALL_DIR) $(1)/usr/libexec/led-trigger
	$(INSTALL_BIN) ./files/rssi $(1)/usr/libexec/led-trigger/
endef

$(eval $(call BuildPackage,rssileds))
