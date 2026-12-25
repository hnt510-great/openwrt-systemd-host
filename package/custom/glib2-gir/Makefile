include $(TOPDIR)/rules.mk
PKG_NAME:=glib2-gir
PKG_VERSION:=2.90.3
PKG_RELEASE:=1
PKG_SOURCE:=glib-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=@GNOME/glib/2.90
PKG_HASH:=03210c169b2e5f122fd7e12070c7423f4fbf9139cecdeb9c6a11ef4d46773574
PKG_BUILD_DIR:=$(BUILD_DIR)/glib-gir-$(PKG_VERSION)
PKG_UNPACK:=mkdir -p $(PKG_BUILD_DIR); xzcat $(DL_DIR)/$(PKG_SOURCE) | $(TAR) --strip-components=1 -C $(PKG_BUILD_DIR) -xf -
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=gobject-introspection-dev libpcre2-dev libffi-dev libattr-dev zlib-dev util-linux-dev
NATIVE_TOOL_DEPENDS:=python3

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk

MESON_ARGS += \
	-Ddefault_library=shared -Dintrospection=enabled -Dtests=false \
	-Dlibmount=enabled -Dxattr=true -Dselinux=disabled -Dlibelf=disabled \
	-Dglib_debug=disabled -Dglib_assert=false -Druntime_dir=/run -Dnls=disabled

define Build/Compile
	$(call Build/Compile/Meson)
	$(NATIVE_PKG_RUN) --script 'g-ir-compiler \
		--includedir=/work/src/$(MESON_BUILD_SUBDIR)/girepository/introspection \
		/usr/share/gir-1.0/cairo-1.0.gir -o /work/src/cairo-1.0.typelib'
endef

define Package/glib2-gir
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=GLib GObject and Gio introspection metadata
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +glib2 +libgirepository2 +gobject-introspection
endef

define Package/glib2-gir-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=GLib GIR development metadata
  DEPENDS:=+glib2-gir +gobject-introspection-dev
endef

define Package/glib2-gir/install
	$(INSTALL_DIR) $(1)/usr/lib/girepository-1.0
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/girepository-1.0/*.typelib $(PKG_BUILD_DIR)/cairo-1.0.typelib $(1)/usr/lib/girepository-1.0/
endef

define Package/glib2-gir-dev/install
	$(INSTALL_DIR) $(1)/usr/share/gir-1.0
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/share/gir-1.0/*.gir $(1)/usr/share/gir-1.0/
endef

$(eval $(call BuildPackage,glib2-gir))
$(eval $(call BuildPackage,glib2-gir-dev))
