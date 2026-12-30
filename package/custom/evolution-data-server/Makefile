include $(TOPDIR)/rules.mk

PKG_NAME:=evolution-data-server
PKG_VERSION:=3.62.2
PKG_RELEASE:=1
PKG_SOURCE:=evolution-data-server-3.62.2.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/evolution-data-server/3.62/
PKG_HASH:=7872fc206b682e8fd8899bb251ad8790704f7b84f3bade48700051333573253d
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1

NATIVE_DEV_DEPENDS:=glib2-gir-dev libical-glib-dev libsoup3-dev libsecret-dev libxml2-dev \
	libsqlite3-dev util-linux-dev libnss-dev nspr-dev icu-dev json-glib-dev zlib-dev
NATIVE_TOOL_DEPENDS:=glib2-utils gettext-tools

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk

define Package/evolution-data-server
  SECTION:=utils
  CATEGORY:=Utilities
  SUBMENU:=GNOME desktop
  TITLE:=GNOME calendar and address-book data services
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC @OPENWRT_SYSTEMD +glibc-gconv +glib2-gir +libical-glib +libsoup3 +libsecret +libxml2 +libsqlite3 +libuuid +libnss +nspr +icu +json-glib +zlib
endef

CMAKE_OPTIONS += -DLIB_SUFFIX= -DENABLE_TESTS=OFF -DENABLE_INSTALLED_TESTS=OFF \
	-DCMAKE_SKIP_RPATH=OFF -DCMAKE_INSTALL_RPATH_USE_LINK_PATH=OFF \
	-DENABLE_EXAMPLES=OFF -DENABLE_GTK=OFF -DENABLE_GTK4=OFF \
	-DENABLE_GOA=OFF -DENABLE_WEATHER=OFF -DENABLE_CANBERRA=OFF \
	-DENABLE_INTROSPECTION=ON -DENABLE_VALA_BINDINGS=OFF -DENABLE_GTK_DOC=OFF \
	-DWITH_KRB5=OFF -DWITH_OPENLDAP=OFF -DWITH_LIBDB=OFF \
	-DWITH_SYSTEMDUSERUNITDIR=/usr/lib/systemd/user
define Package/evolution-data-server-dev
  $(call Package/evolution-data-server)
  TITLE+= development files
  DEPENDS:=+evolution-data-server +glib2-dev +libical-glib-dev +libsoup3-dev +libsecret-dev +json-glib-dev +libxml2-dev
endef

define Package/evolution-data-server-dev/install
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

define Package/evolution-data-server/install
	$(CP) $(PKG_INSTALL_DIR)/usr $(1)/
	[ ! -d $(PKG_INSTALL_DIR)/etc ] || $(CP) $(PKG_INSTALL_DIR)/etc $(1)/
	$(RM) -r $(1)/usr/include $(1)/usr/lib/pkgconfig $(1)/usr/lib/cmake $(1)/usr/share/gir-1.0 $(1)/usr/share/gtk-doc
	find $(1)/usr/lib -name '*.so' -type l -delete
endef

$(eval $(call BuildPackage,evolution-data-server))

$(eval $(call BuildPackage,evolution-data-server-dev))
