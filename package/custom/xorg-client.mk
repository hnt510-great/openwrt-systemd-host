# Native X.Org library packaging using Autotools.
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
PKG_FILE_DEPENDS+=$(CURDIR)/../xorg-client.mk
PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=COPYING

include $(INCLUDE_DIR)/package.mk

NATIVE_DEV_DEPENDS+=xorgproto $(XORG_DEV_DEPENDS)
NATIVE_TOOL_DEPENDS+=util-macros

define Package/$(PKG_NAME)
  SECTION:=libs
  CATEGORY:=Libraries
  SUBMENU:=X.Org client libraries
  TITLE:=$(PKG_NAME) X.Org client library
  URL:=https://www.x.org/
  DEPENDS:=$(XORG_DEPENDS)
endef

NATIVE_TOOL_DEPENDS+=autoconf automake libtool

define Build/Configure
	$(NATIVE_PKG_RUN) -- /usr/bin/autoreconf -fi
	$(call Build/Configure/Default)
endef

NATIVE_CONFIGURE_ARGS += --disable-static --disable-specs --disable-docs --disable-devel-docs --without-xmlto --without-fop --without-xsltproc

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
