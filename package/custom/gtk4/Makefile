include $(TOPDIR)/rules.mk

PKG_NAME:=gtk4
PKG_VERSION:=4.24.2
PKG_RELEASE:=1
PKG_SOURCE:=gtk-4.24.2.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gtk/4.24/
PKG_HASH:=05561abc25d1b1400136bf79ab68830cb4b053d1922ae97e551b3f19755bf3cb
PKG_LICENSE:=LGPL-2.1-or-later
PKG_BUILD_DIR:=$(BUILD_DIR)/gtk-$(PKG_VERSION)
NATIVE_DEV_DEPENDS:=libX11-dev libXrender-dev libXi-dev libXext-dev libXrandr-dev \
	libXcursor-dev libXdamage-dev libXfixes-dev libXinerama-dev glib2-gir-dev \
	libgraphene-dev libpango-dev libgdk-pixbuf-dev libcairo-dev libepoxy-dev libwayland-dev \
	wayland-protocols-dev libxkbcommon-dev libglvnd-dev libmesa-dev libjpeg-turbo-dev \
	libpng-dev libtiff-dev libdrm-dev fontconfig-dev
NATIVE_TOOL_DEPENDS:=iso-codes wayland-scanner libxml2-utils glib2-utils gettext-tools
GNOME_TITLE:=GTK4 Wayland and X11 toolkit
GNOME_DEPENDS:=+libX11 +libXrender +libXi +libXext +libXrandr +libXcursor +libXdamage +libXfixes +libXinerama +iso-codes +glib2-gir +libgraphene +libpango +libgdk-pixbuf +libcairo +libepoxy +libwayland +libxkbcommon +libmesa +libjpeg +libpng +libtiff +libdrm +fontconfig
GNOME_MESON_ARGS:=-Dx11-backend=true -Dwayland-backend=true -Dbroadway-backend=false -Dvulkan=disabled -Dmedia-gstreamer=disabled -Dprint-cups=disabled -Dprint-cpdb=disabled -Dcloudproviders=disabled -Dtracker=disabled -Dcolord=disabled -Dsysprof=disabled -Daccesskit=disabled -Dintrospection=enabled -Ddocumentation=false -Dman-pages=false -Dbuild-tests=false -Dbuild-testsuite=false -Dbuild-examples=false -Dbuild-demos=false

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
  DEPENDS:=+$(PKG_NAME) +libgraphene-dev +libpango-dev +libgdk-pixbuf-dev \
	+libcairo-dev +glib2-dev +libX11-dev +libwayland-dev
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
