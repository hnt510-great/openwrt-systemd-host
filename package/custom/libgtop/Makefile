include $(TOPDIR)/rules.mk

PKG_NAME:=libgtop
PKG_VERSION:=2.41.5
PKG_RELEASE:=1
PKG_SOURCE:=libgtop-2.41.5.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/libgtop/2.41/
PKG_HASH:=e23e58345c8cd4db99138ca4fd68ea9030f8f68f74cca9d5a88dd480e5d42482
PKG_BUILD_DIR:=$(BUILD_DIR)/libgtop-$(PKG_VERSION)
PKG_LICENSE:=GPL-2.0-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1

NATIVE_DEV_DEPENDS:=glib2-dev libXau-dev

include $(INCLUDE_DIR)/package.mk

define Package/libgtop
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=libgtop GNOME Settings library
  DEPENDS:=+glib2 +libXau
endef

NATIVE_CONFIGURE_ARGS += --disable-introspection --without-x

define Package/libgtop-dev
  $(call Package/libgtop)
  TITLE+= development files
  DEPENDS:=+libgtop +glib2-dev
endef

define Package/libgtop-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib
	[ ! -d $(PKG_INSTALL_DIR)/usr/include ] || $(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	for dir in lib/pkgconfig lib/cmake share/gir-1.0; do \
		[ ! -d $(PKG_INSTALL_DIR)/usr/$$$$dir ] || { \
			$(INSTALL_DIR) $(1)/usr/$$$$dir && \
			$(CP) $(PKG_INSTALL_DIR)/usr/$$$$dir/. $(1)/usr/$$$$dir/; \
		}; \
	done
	for lib in $(PKG_INSTALL_DIR)/usr/lib/*.so; do \
		[ ! -L "$$$$lib" ] || $(CP) "$$$$lib" $(1)/usr/lib/; \
	done
endef

define Package/libgtop/install
	$(CP) $(PKG_INSTALL_DIR)/usr $(1)/
	[ ! -d $(PKG_INSTALL_DIR)/etc ] || $(CP) $(PKG_INSTALL_DIR)/etc $(1)/
	$(RM) -r $(1)/usr/include $(1)/usr/lib/pkgconfig $(1)/usr/share/gir-1.0 $(1)/usr/share/gtk-doc $(1)/usr/share/man
	find $(1) -type f \( -name '*.a' -o -name '*.la' \) -delete
	find $(1)/usr/lib -name '*.so' -type l -delete
endef

$(eval $(call BuildPackage,libgtop))

$(eval $(call BuildPackage,libgtop-dev))
