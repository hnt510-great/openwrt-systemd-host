include $(TOPDIR)/rules.mk
PKG_NAME:=pygobject
PKG_VERSION:=3.58.1
PKG_RELEASE:=1
PKG_SOURCE:=pygobject-3.58.1.tar.gz
PKG_SOURCE_URL:=https://download.gnome.org/sources/pygobject/3.58/
PKG_HASH:=4c80598ade17fbaa7798e01a25d0bf29ce109740786026a074c5c62bb3e79d23
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=python3-dev python3-cairo-dev glib2-dev libgirepository2-dev libffi-dev
NATIVE_TOOL_DEPENDS:=python3

include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/feeds/packages/lang/python/python3-package.mk
include $(INCLUDE_DIR)/meson.mk
MESON_ARGS += -Dpython=/usr/bin/python3 -Dpython.platlibdir=$(PYTHON3_PKG_DIR) \
	-Dpython.purelibdir=$(PYTHON3_PKG_DIR) -Dtests=false -Dpycairo=enabled

define Package/python3-gobject
  SECTION:=lang
  CATEGORY:=Languages
  SUBMENU:=Python
  TITLE:=pygobject Python bindings
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +python3-cairo +glib2-gir +libgirepository2 +libffi
endef

define Package/python3-gobject/install
	$(INSTALL_DIR) $(1)/$(PYTHON3_PKG_DIR)
	$(CP) $(PKG_INSTALL_DIR)/$(PYTHON3_PKG_DIR)/. $(1)/$(PYTHON3_PKG_DIR)/
endef

define Package/python3-gobject-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=PyGObject headers and pkg-config metadata
  DEPENDS:=+python3-gobject +python3-dev +glib2-dev +libgirepository2-dev +libffi-dev
endef

define Package/python3-gobject-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/pygobject-3.0 $(1)/usr/include/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/pygobject-3.0.pc $(1)/usr/lib/pkgconfig/
endef

$(eval $(call BuildPackage,python3-gobject))
$(eval $(call BuildPackage,python3-gobject-dev))
