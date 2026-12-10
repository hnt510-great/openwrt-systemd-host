include $(TOPDIR)/rules.mk

PKG_NAME:=libX11
PKG_VERSION:=1.8.14
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://xorg.freedesktop.org/archive/individual/lib/
PKG_HASH:=bbc78c46217174655c2b32b138ad119f3ac15f50808b4d0b3a2677a4b1afc950

XORG_DEPENDS:=+libxcb +libpthread

XORG_DEV_DEPENDS:=libxcb-dev xtrans

include ../xorg-client.mk

NATIVE_CONFIGURE_ARGS += --enable-xthreads --enable-xlocaledir --with-locale-lib-dir=/usr/share/X11/locale

define Package/libX11/install
	$(INSTALL_DIR) $(1)/usr/lib $(1)/usr/share/X11
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so.* $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/X11/locale $(1)/usr/share/X11/
endef

$(call BuildPackageXorgClient)
