include $(TOPDIR)/rules.mk

PKG_NAME:=gweather-locations
PKG_VERSION:=2026.2
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/gweather-locations/2026/
PKG_HASH:=e7570a3661e0a752a06387b2032585cf588fc56770b1f9f39f1a55d17b2835fe
PKG_LICENSE:=GPL-2.0-or-later
PKG_LICENSE_FILES:=COPYING
PKG_INSTALL:=1
NATIVE_TOOL_DEPENDS:=python3 python3-gobject glib2-gir gettext-tools

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk

define Package/gweather-locations
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=Location database for libgweather
  URL:=https://gitlab.gnome.org/GNOME/gweather-locations
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC
endef

define Build/Configure
	# The upstream generator serializes GVariant data in native endianness.
	$(NATIVE_PKG_RUN) -- /usr/bin/python3 -c 'import sys; assert sys.byteorder == "little"'
	$(call Build/Configure/Meson)
endef

define Package/gweather-locations-dev
  $(call Package/gweather-locations)
  TITLE+= development files
  DEPENDS:=+gweather-locations
endef

define Package/gweather-locations-dev/install
	$(INSTALL_DIR) $(1)/usr/share/pkgconfig
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/share/pkgconfig/gweather-locations.pc $(1)/usr/share/pkgconfig/
endef

define Package/gweather-locations/install
	$(INSTALL_DIR) $(1)/usr/lib $(1)/usr/share
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/gweather-locations $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/gweather-locations $(1)/usr/share/
	[ ! -d $(PKG_INSTALL_DIR)/usr/share/locale ] || $(CP) $(PKG_INSTALL_DIR)/usr/share/locale $(1)/usr/share/
endef

$(eval $(call BuildPackage,gweather-locations))
$(eval $(call BuildPackage,gweather-locations-dev))
