include $(TOPDIR)/rules.mk

PKG_NAME:=xorgproto
PKG_VERSION:=2026.1
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://xorg.freedesktop.org/archive/individual/proto/
PKG_HASH:=f9bfe4a9ed8c8ab9d2a3b0d49797f046052dadd06b7a8b45dbffaffb137e8290

PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=COPYING
PKG_INSTALL:=1
include $(INCLUDE_DIR)/package.mk

NATIVE_TOOL_DEPENDS:=util-macros
NATIVE_CONFIGURE_ARGS+=--disable-specs --disable-docs --without-xmlto --without-fop --without-xsltproc

define Package/xorgproto
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=X.Org protocol headers
  PKGARCH:=all
endef

define Package/xorgproto/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/share/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/share/pkgconfig/*.pc $(1)/usr/share/pkgconfig/
endef

$(eval $(call BuildPackage,xorgproto))
