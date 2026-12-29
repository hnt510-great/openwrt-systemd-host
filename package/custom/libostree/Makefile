include $(TOPDIR)/rules.mk

PKG_NAME:=libostree
PKG_VERSION:=2026.8
PKG_RELEASE:=1
PKG_SOURCE:=libostree-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://github.com/ostreedev/ostree/releases/download/v$(PKG_VERSION)
PKG_HASH:=d21add5ffaabfdbacfe267be3d6dfefb739935f07ae8e105ff0d3c1c32c6efb9
PKG_LICENSE:=LGPL-2.1-or-later
PKG_LICENSE_FILES:=COPYING
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=glib2-dev liblzma-dev zlib-dev e2fsprogs-dev libcurl-dev libgpgme-dev libarchive-dev util-linux-dev systemd-dev

include $(INCLUDE_DIR)/package.mk

define Package/libostree
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=libostree for the native Flatpak desktop
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC @OPENWRT_SYSTEMD +glib2 +liblzma +zlib +libe2p +libcurl +libgpgme +libarchive +libmount +libsystemd +libgcc
endef

NATIVE_CONFIGURE_ARGS += --with-curl --without-soup --without-soup3 --with-gpgme --without-selinux --without-avahi --without-composefs --disable-rofiles-fuse --disable-man --disable-gtk-doc --disable-introspection --disable-installed-tests --without-dracut --without-mkinitcpio


define Package/libostree-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/*.pc $(1)/usr/lib/pkgconfig/
endef

define Package/libostree/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so.* $(1)/usr/lib/
endef

define Package/libostree-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for libostree
  DEPENDS:=+libostree +glib2-dev +liblzma-dev +zlib-dev +libcurl-dev +libgpgme-dev +libgpg-error-dev +libarchive-dev +systemd-dev
endef

$(eval $(call BuildPackage,libostree))
$(eval $(call BuildPackage,libostree-dev))
