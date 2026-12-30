#
# Copyright (C) 2006-2008 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=ead
PKG_RELEASE:=3

NATIVE_DEV_DEPENDS:=libpcap-dev
PKG_BUILD_DIR:=$(BUILD_DIR)/ead

PKG_MAINTAINER:=Felix Fietkau <nbd@nbd.name>
PKG_LICENSE:=GPL-2.0
PKG_FIXUP:=autoreconf

include $(INCLUDE_DIR)/package.mk

define Package/ead
  SECTION:=net
  CATEGORY:=Base system
  DEPENDS:=+libpcap
  TITLE:=Emergency Access Daemon
  URL:=https://bridge.sourceforge.net/
endef

define Package/ead/description
  Provides remote access to your device even if IP and firewall
  configuration settings are defunct
endef

CONFIGURE_PATH = tinysrp

NATIVE_EXTRA_CFLAGS += -Wno-error=implicit-function-declaration

define Build/Configure
	$(NATIVE_PKG_RUN) --script 'cd tinysrp && ./configure $(NATIVE_CONFIGURE_ARGS)'
endef

define Package/ead/install
	$(INSTALL_DIR) $(1)/sbin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/ead $(1)/sbin/
endef

$(eval $(call BuildPackage,ead))
