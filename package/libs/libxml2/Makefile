include $(TOPDIR)/rules.mk

PKG_NAME:=libxml2
PKG_VERSION:=2.15.4
PKG_RELEASE:=1
PKG_BUILD_DEPENDS:=cmake ninja

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=@GNOME/libxml2/$(basename $(PKG_VERSION))
PKG_HASH:=98087fd181d9070724f3fbc65c7377db03038eb92bd882374daff44940138821

PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=Copyright
PKG_CPE_ID:=cpe:/a:xmlsoft:libxml2

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk
include $(INCLUDE_DIR)/nls.mk

define Package/libxml2
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=Gnome XML library
  URL:=https://gitlab.gnome.org/GNOME/libxml2
DEPENDS:=+zlib +liblzma
  ABI_VERSION:=16
endef

define Package/libxml2/description
 A library for manipulating XML and HTML resources.
endef

define Package/libxml2-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for libxml2
  URL:=https://gitlab.gnome.org/GNOME/libxml2
# The installed CMake exports also reference xmllint and xmlcatalog.
DEPENDS:=+libxml2 +libxml2-utils +zlib-dev +liblzma-dev
endef

define Package/libxml2-dev/description
  A library for manipulating XML and HTML resources.

  This package contains the headers and xml2-config binary.
endef

define Package/libxml2-utils
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=XML command line utilities (xmllint...)
  URL:=https://gitlab.gnome.org/GNOME/libxml2
  DEPENDS:=+libxml2
endef

define Package/libxml2-utils/description
  This package contains the binaries xmllint and xmlcatalog
  from libxml2, a library for manipulating XML and HTML resources.
endef

NATIVE_DEV_DEPENDS:=zlib-dev liblzma-dev
NATIVE_TOOL_DEPENDS:=cmake ninja

CMAKE_OPTIONS := \
	-DBUILD_SHARED_LIBS=ON \
	-DLIBXML2_WITH_ZLIB=ON \
	-DLIBXML2_WITH_LZMA=ON \
	-DLIBXML2_WITH_ICONV=ON \
	-DLIBXML2_WITH_THREADS=ON \
	-DLIBXML2_WITH_ISO8859X=OFF \
	-DLIBXML2_WITH_MODULES=OFF \
	-DLIBXML2_WITH_PYTHON=OFF \
	-DLIBXML2_WITH_TESTS=OFF

define Package/libxml2/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libxml2.so.* $(1)/usr/lib/
endef

define Package/libxml2-dev/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(CP) $(PKG_INSTALL_DIR)/usr/bin/xml2-config $(1)/usr/bin/
	$(SED) "s,$(STAGING_DIR),,g" $(1)/usr/bin/xml2-config

	$(INSTALL_DIR) $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/include/* $(1)/usr/include/

	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libxml2.so $(1)/usr/lib/

	$(INSTALL_DIR) $(1)/usr/lib/{cmake,pkgconfig}
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/{cmake,pkgconfig} $(1)/usr/lib/
	$(SED) "s,$(STAGING_DIR),,g" $(1)/usr/lib/pkgconfig/*.pc
endef

define Package/libxml2-utils/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(CP) $(PKG_INSTALL_DIR)/usr/bin/xmllint $(1)/usr/bin/
	$(CP) $(PKG_INSTALL_DIR)/usr/bin/xmlcatalog $(1)/usr/bin/
endef

$(eval $(call BuildPackage,libxml2))
$(eval $(call BuildPackage,libxml2-dev))
$(eval $(call BuildPackage,libxml2-utils))
