# Shared native GNOME packaging. Generators run in the native Meson sandbox.
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
PKG_FILE_DEPENDS+=$(INCLUDE_DIR)/gnome-package.mk

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk
include $(INCLUDE_DIR)/gobject-introspection.mk

define Package/$(PKG_NAME)
  SECTION:=utils
  CATEGORY:=Utilities
  SUBMENU:=GNOME desktop
  TITLE:=$(GNOME_TITLE)
  URL:=https://www.gnome.org/
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC @OPENWRT_SYSTEMD $(GNOME_DEPENDS)
endef

MESON_ARGS += --prefix=/usr --libdir=lib --libexecdir=libexec \
	--sysconfdir=/etc --localstatedir=/var --wrap-mode=nodownload $(GNOME_MESON_ARGS)

define Package/$(PKG_NAME)-dev
  $(call Package/$(PKG_NAME))
  TITLE+= development files
  DEPENDS:=+$(PKG_NAME) +glib2-dev $(GNOME_DEV_DEPENDS)
endef

define Package/$(PKG_NAME)-dev/install
	$(INSTALL_DIR) $(1)/usr/lib
	for dir in include lib/cmake lib/pkgconfig share/pkgconfig share/gir-1.0 share/vala; do \
		[ ! -d $(PKG_INSTALL_DIR)/usr/$$$$dir ] || { \
			$(INSTALL_DIR) $(1)/usr/$$$$dir && \
			$(CP) $(PKG_INSTALL_DIR)/usr/$$$$dir/. $(1)/usr/$$$$dir/; \
		}; \
	done
	$(if $(GNOME_PRIVATE_GIR_DIR),$(INSTALL_DIR) $(1)/usr/$(GNOME_PRIVATE_GIR_DIR))
	$(if $(GNOME_PRIVATE_GIR_DIR),$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/$(GNOME_PRIVATE_GIR_DIR)/*.gir $(1)/usr/$(GNOME_PRIVATE_GIR_DIR)/)
	[ ! -d $(PKG_INSTALL_DIR)/usr/lib ] || find $(PKG_INSTALL_DIR)/usr/lib -name '*.so' -type l | while IFS= read -r lib; do \
		rel="$$$${lib#$(PKG_INSTALL_DIR)}"; \
		$(INSTALL_DIR) "$(1)$$$${rel%/*}" && $(CP) "$$$$lib" "$(1)$$$$rel" || exit 1; \
	done
endef

define Package/$(PKG_NAME)/install
	[ ! -d $(PKG_INSTALL_DIR)/usr ] || $(CP) $(PKG_INSTALL_DIR)/usr $(1)/
	[ ! -d $(PKG_INSTALL_DIR)/etc ] || $(CP) $(PKG_INSTALL_DIR)/etc $(1)/
	$(RM) -r $(1)/usr/include $(1)/usr/lib/cmake $(1)/usr/lib/pkgconfig \
		$(1)/usr/share/pkgconfig $(1)/usr/share/gir-1.0 $(1)/usr/share/vala \
		$(1)/usr/share/gtk-doc $(1)/usr/share/doc $(1)/usr/share/man
	find $(1) -type f \( -name '*.a' -o -name '*.la' \) -delete
	$(if $(GNOME_PRIVATE_GIR_DIR),$(RM) $(1)/usr/$(GNOME_PRIVATE_GIR_DIR)/*.gir)
	find $(1) -path '*/lib/*' -name '*.so' -type l -delete
endef

define Package/$(PKG_NAME)/postinst
#!/bin/sh
[ -n "$$IPKG_INSTROOT" ] || /usr/libexec/glib2-cache-update
exit 0
endef
