include $(TOPDIR)/rules.mk

PKG_NAME:=libudisks2
PKG_VERSION:=2.12.1
PKG_RELEASE:=1
PKG_SOURCE:=udisks-2.12.1.tar.bz2
PKG_SOURCE_URL:=https://github.com/storaged-project/udisks/releases/download/udisks-2.12.1/
PKG_HASH:=8ce6fec464c309d6413869b19bc7bc6e80491c36c9a7cb0bd03332712d5d2381
PKG_BUILD_DIR:=$(BUILD_DIR)/udisks-$(PKG_VERSION)
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1

NATIVE_DEV_DEPENDS:=glib2-gir-dev polkit-dev
NATIVE_TOOL_DEPENDS:=glib2-utils

include $(INCLUDE_DIR)/package.mk

define Package/libudisks2
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=libudisks2 GNOME Settings library
  DEPENDS:=+glib2-gir +polkit
endef

NATIVE_CONFIGURE_ARGS += --disable-daemon --disable-man --disable-gtk-doc --enable-introspection

define Package/libudisks2-dev
  $(call Package/libudisks2)
  TITLE+= development files
  DEPENDS:=+libudisks2 +glib2-dev
endef

define Package/libudisks2-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib
	[ ! -d $(PKG_INSTALL_DIR)/usr/include ] || $(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	for dir in lib/pkgconfig lib/cmake share/gir-1.0; do \
		[ ! -d $(PKG_INSTALL_DIR)/usr/$$$$dir ] || { \
			$(INSTALL_DIR) $(1)/usr/$$$$dir && \
			$(CP) $(PKG_INSTALL_DIR)/usr/$$$$dir/. $(1)/usr/$$$$dir/; \
		}; \
	done
	for lib in $(PKG_INSTALL_DIR)/usr/lib/*.so; do \
		[ ! -L "$$$$lib" ] || $(CP) "$$$$lib" $(1)/usr/lib/; \
	done
endef

define Package/libudisks2/install
	$(CP) $(PKG_INSTALL_DIR)/usr $(1)/
	[ ! -d $(PKG_INSTALL_DIR)/etc ] || $(CP) $(PKG_INSTALL_DIR)/etc $(1)/
	$(RM) -r $(1)/usr/include $(1)/usr/lib/pkgconfig $(1)/usr/share/gir-1.0 $(1)/usr/share/gtk-doc $(1)/usr/share/man
	find $(1) -type f \( -name '*.a' -o -name '*.la' \) -delete
	find $(1)/usr/lib -name '*.so' -type l -delete
endef

$(eval $(call BuildPackage,libudisks2))

$(eval $(call BuildPackage,libudisks2-dev))
