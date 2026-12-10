include $(TOPDIR)/rules.mk

PKG_NAME:=libunistring
PKG_VERSION:=1.5
PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),1)

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=@GNU/$(PKG_NAME)
PKG_HASH:=fe89007a8a414ae4790b816b86859e877d3ab135db3c37f06541ff7e85ac344b

PKG_BUILD_PARALLEL:=1
PKG_INSTALL:=1

PKG_LICENSE:=GPL-3.0
PKG_LICENSE_FILES:=COPYING
PKG_CPE_ID:=cpe:/a:gnu:$(PKG_NAME)

include $(INCLUDE_DIR)/package.mk

define Package/libunistring
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=libunistring
  URL:=https://www.gnu.org/software/libunistring
endef

define Package/libunistring/description
  This library provides functions for manipulating Unicode strings
  and for manipulating C strings according to the Unicode standard.
endef

TARGET_CFLAGS += $(FPIC)

CONFIGURE_ARGS += \
	--enable-static \
	--enable-shared \
	--without-libiconv-prefix \
	--with-pic

define Package/libunistring/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libunistring.so.* $(1)/usr/lib/
endef

define Package/libunistring-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for libunistring
  URL:=https://www.gnu.org/software/libunistring
  DEPENDS:=+libunistring
  EXTRA_DEPENDS:=libunistring (=$(PKG_VERSION)-r$(PKG_RELEASE))
endef

NATIVE_CONFIGURE_ARGS += \
	--enable-shared \
	--disable-static \
	--without-libiconv-prefix \
	--with-pic

define Package/libunistring-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/include/* $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libunistring.so $(1)/usr/lib/
endef

$(eval $(call BuildPackage,libunistring))
$(eval $(call BuildPackage,libunistring-dev))
