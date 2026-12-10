include $(TOPDIR)/rules.mk
PKG_NAME:=pycairo
PKG_VERSION:=1.29.2
PKG_RELEASE:=1
PKG_SOURCE:=pycairo-1.29.2.tar.gz
PKG_SOURCE_URL:=https://files.pythonhosted.org/packages/source/p/pycairo/
PKG_HASH:=3e69fff74fe64f5ba2dfa31f67c6bdf26413342574047437d2ac520d35e9a489
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=python3-dev libcairo-dev libpng-dev libfreetype-dev fontconfig-dev pixman-dev zlib-dev \
	libX11-dev libXext-dev libXrender-dev libxcb-dev libexpat-dev
NATIVE_TOOL_DEPENDS:=python3

include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/feeds/packages/lang/python/python3-package.mk
include $(INCLUDE_DIR)/meson.mk
MESON_ARGS += -Dpython=/usr/bin/python3 -Dpython.platlibdir=$(PYTHON3_PKG_DIR) \
	-Dpython.purelibdir=$(PYTHON3_PKG_DIR) -Dtests=false

define Package/python3-cairo
  SECTION:=lang
  CATEGORY:=Languages
  SUBMENU:=Python
  TITLE:=pycairo Python bindings
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +python3 +libcairo
endef

define Package/python3-cairo-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Python Cairo development files
  DEPENDS:=+python3-cairo +libcairo-dev +python3-dev
endef

define Package/python3-cairo-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/pycairo $(1)/usr/include/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/py3cairo.pc $(1)/usr/lib/pkgconfig/
endef

define Package/python3-cairo/install
	$(INSTALL_DIR) $(1)/$(PYTHON3_PKG_DIR)
	$(CP) $(PKG_INSTALL_DIR)/$(PYTHON3_PKG_DIR)/. $(1)/$(PYTHON3_PKG_DIR)/
endef
$(eval $(call BuildPackage,python3-cairo))
$(eval $(call BuildPackage,python3-cairo-dev))
