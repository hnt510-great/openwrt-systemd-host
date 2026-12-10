include $(TOPDIR)/rules.mk

PKG_NAME:=libei
PKG_VERSION:=1.6.0
PKG_RELEASE:=1
PKG_SOURCE:=libei-1.6.0.tar.gz
PKG_SOURCE_URL:=https://gitlab.freedesktop.org/libinput/libei/-/archive/1.6.0/
PKG_HASH:=81b4b967f0e5938492434a04f7ea2e6c6d96d3e6c44700bc691821f82281e602
PKG_LICENSE:=LGPL-2.1-or-later
NATIVE_DEV_DEPENDS:=libevdev-dev libxkbcommon-dev libinput-dev systemd-dev
NATIVE_TOOL_DEPENDS:=python3
GNOME_TITLE:=libei
GNOME_DEPENDS:=+libevdev +libxkbcommon +libinput +libsystemd
GNOME_MESON_ARGS:=-Dlibei=enabled -Dlibeis=enabled -Dliboeffis=enabled -Dtests=disabled -Ddocumentation=[]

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
  DEPENDS:=+$(PKG_NAME)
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
