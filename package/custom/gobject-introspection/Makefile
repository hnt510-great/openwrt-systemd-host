include $(TOPDIR)/rules.mk

PKG_NAME:=gobject-introspection
PKG_VERSION:=1.86.0
PKG_RELEASE:=1
PKG_SOURCE:=gobject-introspection-1.86.0.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gobject-introspection/1.86/
PKG_HASH:=920d1a3fcedeadc32acff95c2e203b319039dd4b4a08dd1a2dfd283d19c0b9ae
PKG_LICENSE:=LGPL-2.0-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1

NATIVE_DEV_DEPENDS:=glib2-dev libffi-dev python3-dev
NATIVE_TOOL_DEPENDS:=python3 python3-setuptools

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk

MESON_ARGS += \
	-Dpython=/usr/bin/python3 -Ddefault_library=shared \
	-Dtests=false -Ddoctool=disabled -Dcairo=disabled -Dbuild_introspection_data=false

# GLib's own rules produce its version-specific GIRs against this scanner.
# These opaque GIRs are provided by gobject-introspection itself.
define Build/Compile
	$(call Build/Compile/Meson)
	$(NATIVE_PKG_RUN) --script 'set -e; \
		cp gir/cairo-1.0.gir.in gir/cairo-1.0.gir; \
		sed -i "s/@CAIRO_SHARED_LIBRARY@/libcairo-gobject.so.2/g; s/@CAIRO_GIR_PACKAGE@/cairo-gobject/g" gir/cairo-1.0.gir; \
		for ns in GL-1.0 DBus-1.0 libxml2-2.0 fontconfig-2.0 freetype2-2.0 xlib-2.0 xfixes-4.0; do \
			/work/src/$(MESON_BUILD_SUBDIR)/tools/g-ir-compiler --includedir=gir gir/$$$$ns.gir -o gir/$$$$ns.typelib; \
		done'
endef

define Package/gobject-introspection
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=GObject introspection runtime metadata
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +glib2 +libffi
endef

define Package/gobject-introspection-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Tools
  TITLE:=Native GObject introspection tools and GIR files
  DEPENDS:=+gobject-introspection +glib2-dev +python3 +python3-setuptools
endef

define Package/gobject-introspection/install
	$(INSTALL_DIR) $(1)/usr/lib/girepository-1.0
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libgirepository-1.0.so.* $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/gir/*.typelib $(1)/usr/lib/girepository-1.0/
endef

define Package/gobject-introspection-dev/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/usr/lib/pkgconfig $(1)/usr/include $(1)/usr/share
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/g-ir-{scanner,compiler,generate,inspect} $(1)/usr/bin/
	$(CP) $(PKG_INSTALL_DIR)/usr/include/gobject-introspection-1.0 $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libgirepository-1.0.so $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/gobject-introspection $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/gobject-introspection*.pc $(1)/usr/lib/pkgconfig/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/gobject-introspection-1.0 $(1)/usr/share/
	$(INSTALL_DIR) $(1)/usr/share/gir-1.0
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/gir/*.gir $(1)/usr/share/gir-1.0/
endef

$(eval $(call BuildPackage,gobject-introspection))
$(eval $(call BuildPackage,gobject-introspection-dev))
