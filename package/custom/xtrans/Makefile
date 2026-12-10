include $(TOPDIR)/rules.mk

PKG_NAME:=xtrans
PKG_VERSION:=1.6.0
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://xorg.freedesktop.org/archive/individual/lib/
PKG_HASH:=faafea166bf2451a173d9d593352940ec6404145c5d1da5c213423ce4d359e92

PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=COPYING
PKG_INSTALL:=1
include $(INCLUDE_DIR)/package.mk

NATIVE_TOOL_DEPENDS:=util-macros
NATIVE_CONFIGURE_ARGS+=--disable-specs --disable-docs --without-xmlto --without-fop --without-xsltproc

define Package/xtrans
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=X.Org transport headers
  PKGARCH:=all
endef

define Package/xtrans/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/share/aclocal $(1)/usr/share/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/share/aclocal/xtrans.m4 $(1)/usr/share/aclocal/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/share/pkgconfig/xtrans.pc $(1)/usr/share/pkgconfig/
endef

$(eval $(call BuildPackage,xtrans))
