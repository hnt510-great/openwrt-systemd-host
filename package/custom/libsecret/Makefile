include $(TOPDIR)/rules.mk

PKG_NAME:=libsecret
PKG_VERSION:=0.21.8.2
PKG_RELEASE:=1
PKG_SOURCE:=libsecret-0.21.8.2.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/libsecret/0.21/
PKG_HASH:=142948339c5b971d8f6a8c7099521f6fd319b6fe73d2694b4e6d3310ed28b6e6
PKG_LICENSE:=LGPL-2.1-or-later
NATIVE_DEV_DEPENDS:=glib2-gir-dev libgcrypt-dev
GNOME_TITLE:=Secret Service client library
GNOME_DEPENDS:=+glib2-gir +libgcrypt
GNOME_MESON_ARGS:=-Dintrospection=true -Dvapi=false -Dgtk_doc=false -Dmanpage=false -Dbash_completion=disabled -Dtpm2=false -Dpam=false

include $(INCLUDE_DIR)/gnome-package.mk

PKG_BUILD_DEPENDS:=
MESON_VARS:=

define Package/$(PKG_NAME)/install/remove-linker-files
	for lib in $(1)/usr/lib/*.so; do \
		[ ! -L "$$$$lib" ] || rm -f "$$$$lib"; \
	done
endef

Package/$(PKG_NAME)/install += $(newline)$(Package/$(PKG_NAME)/install/remove-linker-files)

$(eval $(call BuildPackage,$(PKG_NAME)))


define Package/$(PKG_NAME)-dev
  $(call Package/$(PKG_NAME))
  TITLE+= development files
  DEPENDS:=+$(PKG_NAME) +glib2-dev +libgcrypt-dev
endef

define Package/$(PKG_NAME)-dev/install
	$(INSTALL_DIR) $(1)/usr/lib
	for dir in include lib/cmake lib/pkgconfig share/pkgconfig share/gir-1.0; do \
		[ ! -d $(PKG_INSTALL_DIR)/usr/$$$$dir ] || { \
			$(INSTALL_DIR) $(1)/usr/$$$$dir && \
			$(CP) $(PKG_INSTALL_DIR)/usr/$$$$dir/. $(1)/usr/$$$$dir/; \
		}; \
	done
	for lib in $(PKG_INSTALL_DIR)/usr/lib/*.so; do \
		[ ! -L "$$$$lib" ] || $(CP) "$$$$lib" $(1)/usr/lib/; \
	done
endef

$(eval $(call BuildPackage,$(PKG_NAME)-dev))
