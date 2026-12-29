# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=trousers
PKG_VERSION:=0.3.15
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=@SF/trousers/trousers/$(PKG_VERSION)
PKG_HASH:=1e5be93e518372acf1d92d2f567d01a46fdb0b730487e544e6fb896c59cac77f
PKG_LICENSE:=BSD-3-Clause
PKG_LICENSE_FILES:=LICENSE
PKG_FIXUP:=autoreconf
PKG_BUILD_PARALLEL:=1
PKG_INSTALL:=1

NATIVE_DEV_DEPENDS += libopenssl-dev

include $(INCLUDE_DIR)/package.mk

define Package/libtspi
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=TrouSerS TPM 1.2 client library
  URL:=https://trousers.sourceforge.net/
  DEPENDS:=+libopenssl +libpthread
endef

define Package/libtspi-dev
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=TrouSerS client development files
  DEPENDS:=+libtspi
endef

NATIVE_CONFIGURE_ARGS += --disable-static --with-api=1.2

# GnuTLS uses the client library. libtrousers is its internal convenience
# library. The separate local TSS daemon is not part of the client API.
define Build/Compile
	$(call Build/Compile/Default,-C src/trspi)
	$(call Build/Compile/Default,-C src/tspi)
endef

define Build/Install
	$(call Build/Install/Default,-C src/include install)
	$(call Build/Install/Default,-C src/tspi install)
endef

define Package/libtspi/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libtspi.so.* $(1)/usr/lib/
endef

define Package/libtspi-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/include/{trousers,tss} $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libtspi.so $(1)/usr/lib/
endef

$(eval $(call BuildPackage,libtspi))
$(eval $(call BuildPackage,libtspi-dev))
