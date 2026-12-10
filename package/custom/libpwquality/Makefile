include $(TOPDIR)/rules.mk

PKG_NAME:=libpwquality
PKG_VERSION:=1.4.5
PKG_RELEASE:=1
PKG_SOURCE:=libpwquality-1.4.5.tar.bz2
PKG_SOURCE_URL:=https://github.com/libpwquality/libpwquality/releases/download/libpwquality-1.4.5/
PKG_HASH:=6fcf18b75d305d99d04d2e42982ed5b787a081af2842220ed63287a2d6a10988
PKG_BUILD_DIR:=$(BUILD_DIR)/libpwquality-$(PKG_VERSION)
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1

NATIVE_DEV_DEPENDS:=libpam-dev

include $(INCLUDE_DIR)/package.mk

define Package/libpwquality
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=libpwquality GNOME Settings library
  DEPENDS:=+libpam
endef

NATIVE_CONFIGURE_ARGS += --disable-python-bindings --disable-cracklib-check

define Package/libpwquality-dev
  $(call Package/libpwquality)
  TITLE+= development files
  DEPENDS:=+libpwquality +libpam-dev
endef

define Package/libpwquality-dev/install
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

define Package/libpwquality/install
	$(CP) $(PKG_INSTALL_DIR)/usr $(1)/
	[ ! -d $(PKG_INSTALL_DIR)/etc ] || $(CP) $(PKG_INSTALL_DIR)/etc $(1)/
	$(RM) -r $(1)/usr/include $(1)/usr/lib/pkgconfig $(1)/usr/share/gir-1.0 $(1)/usr/share/gtk-doc $(1)/usr/share/man
	find $(1) -type f \( -name '*.a' -o -name '*.la' \) -delete
	find $(1)/usr/lib -name '*.so' -type l -delete
endef

$(eval $(call BuildPackage,libpwquality))

$(eval $(call BuildPackage,libpwquality-dev))
