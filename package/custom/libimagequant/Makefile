# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=libimagequant
PKG_VERSION:=2.18.0
PKG_RELEASE:=1

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/ImageOptim/libimagequant/tar.gz/$(PKG_VERSION)?
PKG_HASH:=790d2593a587f9a27cec6245ee7a212b34b0aa63cac6383e550eda01236be636
PKG_LICENSE:=GPL-3.0-or-later
PKG_LICENSE_FILES:=COPYRIGHT

PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1

include $(INCLUDE_DIR)/package.mk
# The last C series uses its own configure script.
NATIVE_CONFIGURE_ARGS := --prefix=/usr --libdir=/usr/lib

define Package/libimagequant
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=Palette quantization library
  URL:=https://github.com/ImageOptim/libimagequant
endef

define Package/libimagequant/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libimagequant.so.* $(1)/usr/lib/
endef

$(eval $(call BuildPackage,libimagequant))

define Package/libimagequant-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for libimagequant
  DEPENDS:=+libimagequant
endef

define Package/libimagequant-dev/install
	$(INSTALL_DIR) $(1)/usr/include
	$(CP) $(PKG_INSTALL_DIR)/usr/include/libimagequant.h $(1)/usr/include/
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libimagequant.so $(1)/usr/lib/
	$(INSTALL_DIR) $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/imagequant.pc $(1)/usr/lib/pkgconfig/
endef

$(eval $(call BuildPackage,libimagequant-dev))
