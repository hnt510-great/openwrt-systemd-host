include $(TOPDIR)/rules.mk

PKG_NAME:=accountsservice
PKG_VERSION:=26.27.3
PKG_RELEASE:=1
PKG_SOURCE:=accountsservice-26.27.3.tar.gz
PKG_SOURCE_URL:=https://gitlab.freedesktop.org/accountsservice/accountsservice/-/archive/26.27.3/
PKG_HASH:=11de07bcd499c2277f78a6fc830d1437654f3397cc7bbed19c28b3818435ba38
PKG_LICENSE:=GPL-3.0-or-later
NATIVE_DEV_DEPENDS:=glib2-gir-dev polkit-dev libjson-c-dev dbus-dev systemd-dev libpam-dev
GNOME_TITLE:=D-Bus account information service
GNOME_DEPENDS:=+glib2-gir +polkit +libjson-c +dbus +libsystemd +libpam
GNOME_MESON_ARGS:=-Dsystemdsystemunitdir=/usr/lib/systemd/system -Dintrospection=true -Dvapi=false -Ddocbook=false -Dgtk_doc=false -Dtests=false -Dlibxcrypt=false -Dadmin_group=wheel

include $(INCLUDE_DIR)/gnome-package.mk

PKG_BUILD_DEPENDS:=
MESON_VARS:=

define Build/Prepare
	$(call Build/Prepare/Default)
	$(SED) "s|run_command(\['./generate-version.sh'\], check: true).stdout().strip()|'$(PKG_VERSION)'|" \
		$(PKG_BUILD_DIR)/meson.build
endef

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
  DEPENDS:=+$(PKG_NAME) +glib2-dev +polkit-dev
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
