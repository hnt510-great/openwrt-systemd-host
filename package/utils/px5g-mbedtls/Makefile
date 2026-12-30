#
# Copyright (C) 2010-2015 Jo-Philipp Wich <jo@mein.io>
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=px5g-mbedtls
PKG_RELEASE:=14
PKG_LICENSE:=LGPL-2.1

PKG_BUILD_FLAGS:=no-mips16

PKG_MAINTAINER:=

NATIVE_DEV_DEPENDS:=libmbedtls-dev

include $(INCLUDE_DIR)/package.mk

define Package/px5g-mbedtls
  SECTION:=utils
  CATEGORY:=Utilities
  SUBMENU:=Encryption
  TITLE:=X.509 certificate generator (using mbedtls)
  DEPENDS:=+libmbedtls
  PROVIDES:=px5g
  VARIANT:=mbedtls
endef

define Package/px5g-mbedtls/description
 Px5g is a tiny standalone X.509 certificate generator.
 It suitable to create key files and certificates in DER
 and PEM format for use with stunnel, uhttpd and others.
endef

define Package/px5g-standalone
  SECTION:=utils
  CATEGORY:=Utilities
  SUBMENU:=Encryption
  TITLE:=X.509 certificate generator (standalone)
  VARIANT:=standalone
endef
Package/px5g-standalone/description = $(Package/px5g-mbedtls/description)

define Build/Prepare
	$(INSTALL_DIR) $(PKG_BUILD_DIR)
	$(CP) ./px5g-mbedtls.c $(PKG_BUILD_DIR)/
endef

PX5G_LIBS:=-lmbedtls -lmbedx509 -lmbedcrypto
ifeq ($(BUILD_VARIANT),standalone)
  PX5G_LIBS:=-Wl,-Bstatic $(PX5G_LIBS) -Wl,-Bdynamic
endif

NATIVE_EXTRA_CFLAGS += -Wall -Werror
NATIVE_EXTRA_LDFLAGS += -Wl,--gc-sections

define Build/Compile
	$(NATIVE_PKG_RUN) --script 'gcc $$$${CPPFLAGS-} $$$${CFLAGS-} -o px5g px5g-mbedtls.c $$$${LDFLAGS-} $(PX5G_LIBS)'
endef

define Package/px5g-mbedtls/install
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/px5g $(1)/usr/sbin/px5g
endef

Package/px5g-standalone/install = $(Package/px5g-mbedtls/install)

$(eval $(call BuildPackage,px5g-mbedtls))
$(eval $(call BuildPackage,px5g-standalone))
