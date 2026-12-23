#
# Copyright (C) 2007-2011 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=iw
PKG_VERSION:=6.17
PKG_RELEASE:=3
 
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=@KERNEL/software/network/iw
PKG_HASH:=7d182e498289ab39b257da6780d562e415377107f50358ee5b55b8cfe40b1e33

PKG_MAINTAINER:=Felix Fietkau <nbd@nbd.name>
PKG_LICENSE:=GPL-2.0
PKG_CPE_ID:=cpe:/a:kernel:iw

PKG_BUILD_FLAGS:=gc-sections lto
NATIVE_DEV_DEPENDS:=libnl-tiny-dev

include $(INCLUDE_DIR)/package.mk

define Package/iw/Default
  SECTION:=net
  CATEGORY:=Network
  TITLE:=cfg80211 interface configuration utility
  URL:=https://wireless.docs.kernel.org/en/latest/en/users/documentation/iw.html
  DEPENDS:= +libnl-tiny
endef

define Package/iw
$(call Package/iw/Default)
  VARIANT:=tiny
  DEFAULT_VARIANT:=1
endef

define Package/iw-full
$(call Package/iw/Default)
  TITLE += (full version)
  VARIANT:=full
  PROVIDES:=iw
endef

define Build/Configure
	echo "const char iw_version[] = \"$(PKG_VERSION)\";" > $(PKG_BUILD_DIR)/version.c
	echo "#!/bin/sh" > $(PKG_BUILD_DIR)/version.sh
	chmod +x $(PKG_BUILD_DIR)/version.sh
endef

IW_CPPFLAGS := -DCONFIG_LIBNL20 -D_GNU_SOURCE

ifeq ($(BUILD_VARIANT),full)
  IW_CPPFLAGS += -DIW_FULL
  IW_MAKE_FLAGS := IW_FULL=1
endif

NATIVE_EXTRA_ENV += LIBS=-lm
NATIVE_MAKE_FLAGS += $(IW_MAKE_FLAGS) NLLIBNAME=libnl-tiny NL1FOUND= NL2FOUND= \
	EXTRA_CFLAGS="$(IW_CPPFLAGS)" V=1

define Package/iw/install
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/iw $(1)/usr/sbin/
endef

Package/iw-full/install=$(Package/iw/install)

$(eval $(call BuildPackage,iw))
$(eval $(call BuildPackage,iw-full))
