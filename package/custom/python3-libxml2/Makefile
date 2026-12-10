include $(TOPDIR)/rules.mk
PKG_NAME:=python3-libxml2
PKG_VERSION:=2.15.4
PKG_RELEASE:=1
PKG_SOURCE:=libxml2-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=@GNOME/libxml2/2.15
PKG_HASH:=98087fd181d9070724f3fbc65c7377db03038eb92bd882374daff44940138821
PKG_BUILD_DIR:=$(BUILD_DIR)/python-libxml2-$(PKG_VERSION)
PKG_UNPACK:=mkdir -p $(PKG_BUILD_DIR); xzcat $(DL_DIR)/$(PKG_SOURCE) | $(TAR) --strip-components=1 -C $(PKG_BUILD_DIR) -xf -
PKG_LICENSE:=MIT
NATIVE_DEV_DEPENDS:=python3-dev libxml2-dev
NATIVE_TOOL_DEPENDS:=python3
include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/feeds/packages/lang/python/python3-package.mk
define Package/python3-libxml2
  SECTION:=lang
  CATEGORY:=Languages
  SUBMENU:=Python
  TITLE:=libxml2 legacy Python bindings
  DEPENDS:=+python3 +libxml2
endef

define Build/Configure
endef

define Build/Compile
	$(CP) $(PKG_BUILD_DIR)/dist-doc/xml $(PKG_BUILD_DIR)/doc/
	$(NATIVE_PKG_RUN) --chdir /work/src/python -- /usr/bin/python3 /work/src/python/generator.py /work/src/python
	$(NATIVE_PKG_RUN) --script 'exec gcc $$$$CFLAGS $$$${CPPFLAGS:-} -fPIC -shared \
		$$$$(pkg-config --cflags python-$(PYTHON3_VERSION) libxml-2.0) -I/work/src/python \
		/work/src/python/libxml2-py.c /work/src/python/libxml.c /work/src/python/types.c \
		-o /work/src/libxml2mod.so $$$$LDFLAGS $$$$(pkg-config --libs libxml-2.0 python-$(PYTHON3_VERSION)-embed)'
endef

define Build/Install
endef

define Package/python3-libxml2/install
	$(INSTALL_DIR) $(1)/$(PYTHON3_PKG_DIR)
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/libxml2mod.so $(1)/$(PYTHON3_PKG_DIR)/
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/python/libxml2.py $(PKG_BUILD_DIR)/python/drv_libxml2.py $(1)/$(PYTHON3_PKG_DIR)/
endef
$(eval $(call BuildPackage,python3-libxml2))
