include $(TOPDIR)/rules.mk

PKG_NAME:=gcr3
PKG_VERSION:=3.41.2
PKG_RELEASE:=2
PKG_SOURCE:=gcr-3.41.2.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gcr/3.41/
PKG_HASH:=bad10f3c553a0e1854649ab59c5b2434da22ca1a54ae6138f1f53961567e1ab7
PKG_LICENSE:=LGPL-2.1-or-later
PKG_BUILD_DIR:=$(BUILD_DIR)/gcr-$(PKG_VERSION)-gnome
PKG_UNPACK:=mkdir -p $(PKG_BUILD_DIR); xzcat $(DL_DIR)/$(PKG_SOURCE) | $(TAR) --strip-components=1 -C $(PKG_BUILD_DIR) -xf -
NATIVE_DEV_DEPENDS:=glib2-dev libgcrypt-dev libgtk3-dev p11-kit-dev systemd-dev
NATIVE_TOOL_DEPENDS:=glib2-utils
GNOME_TITLE:=GNOME keyring certificate support
GNOME_DEPENDS:=+glib2-gir +libgcrypt +libgtk3 +p11-kit
# GNOME Shell provides the system prompter in GNOME. Other desktops
# activate the GTK prompter through the D-Bus service files in this package.
GNOME_MESON_ARGS:=-Dintrospection=false -Dgtk_doc=false -Dgtk=true -Dgpg_path=/usr/bin/gpg -Dssh_agent=false -Dsystemd=enabled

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
  DEPENDS:=+$(PKG_NAME) +libgtk3-dev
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
