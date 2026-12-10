# Native X.Org library packaging using Meson.
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
PKG_FILE_DEPENDS+=$(CURDIR)/../xorg-meson.mk
PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=COPYING

include $(INCLUDE_DIR)/package.mk

NATIVE_DEV_DEPENDS+=xorgproto $(XORG_DEV_DEPENDS)
NATIVE_TOOL_DEPENDS+=util-macros
include $(INCLUDE_DIR)/meson.mk

define Package/$(PKG_NAME)
  SECTION:=libs
  CATEGORY:=Libraries
  SUBMENU:=X.Org client libraries
  TITLE:=$(PKG_NAME) X.Org library
  URL:=https://www.x.org/
  DEPENDS:=$(XORG_DEPENDS)
endef

MESON_ARGS += --wrap-mode=nofallback

define Package/$(PKG_NAME)/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so.* $(1)/usr/lib/
endef

define Package/$(PKG_NAME)-dev
  $(call Package/$(PKG_NAME))
  TITLE+= development files
  DEPENDS:=+$(PKG_NAME) +xorgproto $(addprefix +,$(XORG_DEV_DEPENDS))
endef

define Package/$(PKG_NAME)-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	[ ! -d $(PKG_INSTALL_DIR)/usr/include ] || $(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/*.pc $(1)/usr/lib/pkgconfig/
endef

define BuildPackageXorgClient
  $(eval $(call BuildPackage,$(PKG_NAME)))
  $(eval $(call BuildPackage,$(PKG_NAME)-dev))
endef
