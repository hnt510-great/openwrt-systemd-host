include $(TOPDIR)/rules.mk

PKG_NAME:=desktop-file-utils
PKG_VERSION:=0.29
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://www.freedesktop.org/software/desktop-file-utils/releases/
PKG_HASH:=661f225be4c667abc4962f075717db4252b63c84480f6d37b26050d029da8fa0
PKG_LICENSE:=GPL-2.0-or-later
PKG_LICENSE_FILES:=COPYING
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1

NATIVE_DEV_DEPENDS:=glib2-dev

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk

define Package/desktop-file-utils
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Desktop entry validation and MIME database tools
  URL:=https://www.freedesktop.org/wiki/Software/desktop-file-utils/
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +glib2
endef

define Package/desktop-file-utils/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(CP) $(PKG_INSTALL_DIR)/usr/bin/. $(1)/usr/bin/
endef

$(eval $(call BuildPackage,desktop-file-utils))
