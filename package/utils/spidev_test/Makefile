#
# Copyright (C) 2009 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=spidev-test
PKG_RELEASE:=1
PKG_BUILD_PARALLEL:=1

PKG_LICENSE:=GPL-2.0-only

NATIVE_DEV_DEPENDS:=linux-uapi-headers
LINUX_TOOLS_FILES:=tools/spi
include $(TOPDIR)/package/devel/linux-tools.mk

include $(INCLUDE_DIR)/package.mk

define Package/spidev-test
  SECTION:=utils
  CATEGORY:=Utilities
  DEPENDS:=+kmod-spi-dev
  TITLE:=SPI testing utility
  VERSION:=$(PKG_VERSION)-r$(PKG_RELEASE)
  URL:=https://www.kernel.org
endef

define Package/spidev-test/description
  SPI testing utility.
endef

define Build/Compile
	$(NATIVE_PKG_RUN) --script 'gcc $$$${CPPFLAGS-} $$$${CFLAGS-} -D_GNU_SOURCE -o spidev_test tools/spi/spidev_test.c $$$${LDFLAGS-}'
endef

define Package/spidev-test/install
	$(INSTALL_DIR) $(1)/sbin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/spidev_test $(1)/sbin/
endef

$(eval $(call BuildPackage,spidev-test))
