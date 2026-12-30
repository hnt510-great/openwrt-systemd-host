#
# Copyright (C) 2007-2011 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=tcpdump
PKG_VERSION:=4.99.7
PKG_RELEASE:=1

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://www.tcpdump.org/release/
PKG_HASH:=8be364e28d3b745ef1459b385cd2f4bc0e1ebad7a5d2ebdf70071d6c9b5b9a54

PKG_MAINTAINER:=Felix Fietkau <nbd@nbd.name>
PKG_LICENSE:=BSD-3-Clause
PKG_CPE_ID:=cpe:/a:tcpdump:tcpdump

PKG_FIXUP:=autoreconf
# The upstream aclocal.m4 contains hand-written AC_LBL_* macros.
PKG_REMOVE_FILES:=
PKG_CONFIG_DEPENDS:=CONFIG_PACKAGE_rpcapd
PKG_INSTALL:=1
PKG_BUILD_FLAGS:=gc-sections
PKG_BUILD_PARALLEL:=1

include $(INCLUDE_DIR)/package.mk

NATIVE_TOOL_DEPENDS:=autoconf automake
NATIVE_DEV_DEPENDS:=libpcap-dev
NATIVE_DEV_DEPENDS/full:=libopenssl-dev

define Package/tcpdump/default
  SECTION:=net
  CATEGORY:=Network
  DEPENDS:=+libpcap
  TITLE:=Network monitoring and data acquisition tool
  URL:=https://www.tcpdump.org/
endef

define Package/tcpdump
  $(Package/tcpdump/default)
  DEPENDS+=+libopenssl
  VARIANT:=full
  DEFAULT_VARIANT:=1
endef

define Package/tcpdump-mini
  $(Package/tcpdump/default)
  TITLE+= (minimal version)
  VARIANT:=mini
  PROVIDES:=tcpdump
endef

NATIVE_CONFIGURE_ARGS += \
	--without-cap-ng \
	$(call autoconf_bool,CONFIG_PACKAGE_rpcapd,remote) \
	$(if $(filter full,$(BUILD_VARIANT)),--with-crypto,--without-crypto) \
	$(call autoconf_bool,CONFIG_IPV6,ipv6)

ifeq ($(BUILD_VARIANT),mini)
  NATIVE_EXTRA_CFLAGS += -DTCPDUMP_MINI
  NATIVE_CONFIGURE_ARGS += --disable-smb
  NATIVE_MAKE_FLAGS += TCPDUMP_MINI=1
endif

define Package/tcpdump/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/tcpdump $(1)/usr/bin/
endef

Package/tcpdump-mini/install = $(Package/tcpdump/install)

$(eval $(call BuildPackage,tcpdump))
$(eval $(call BuildPackage,tcpdump-mini))
