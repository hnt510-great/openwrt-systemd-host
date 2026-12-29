include $(TOPDIR)/rules.mk

PKG_NAME:=ustream-ssl
PKG_RELEASE:=1

PKG_SOURCE_PROTO:=git
PKG_SOURCE_URL=$(PROJECT_GIT)/project/ustream-ssl.git
PKG_SOURCE_DATE:=2026-12-16
PKG_SOURCE_VERSION:=56be6cb483d6dc241a46a01b477e45af062123dd
PKG_MIRROR_HASH:=7d9f3fa300f5f9148bd6ef99e05b4ef8da1a7c14d574e80540083d0f8ea2ea4a
CMAKE_INSTALL:=1

PKG_LICENSE:=ISC
PKG_LICENSE_FILES:=

PKG_MAINTAINER:=Felix Fietkau <nbd@nbd.name>

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk

define Package/libustream/default
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=ustream SSL Library
  DEPENDS:=+libubox
  ABI_VERSION:=20201210
endef

define Package/libustream-openssl
  $(Package/libustream/default)
  TITLE += (openssl)
  DEPENDS += +PACKAGE_libustream-openssl:libopenssl
  VARIANT:=openssl
endef

define Package/libustream-wolfssl
  $(Package/libustream/default)
  TITLE += (wolfssl)
  DEPENDS += +PACKAGE_libustream-wolfssl:libwolfssl
  CONFLICTS := libustream-openssl
  VARIANT:=wolfssl
endef

define Package/libustream-mbedtls
  $(Package/libustream/default)
  TITLE += (mbedtls)
  DEPENDS += +PACKAGE_libustream-mbedtls:libmbedtls
  CONFLICTS := libustream-openssl libustream-wolfssl
  VARIANT:=mbedtls
  DEFAULT_VARIANT:=1
endef

NATIVE_DEV_DEPENDS/openssl:=libubox-dev libopenssl-dev
NATIVE_DEV_DEPENDS/mbedtls:=libubox-dev libmbedtls-dev
NATIVE_DEV_DEPENDS/wolfssl:=libubox-dev libwolfssl-dev

define Package/libustream-openssl-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=ustream SSL Library (openssl development files)
  DEPENDS:=+libustream-openssl +libubox-dev +libopenssl-dev
  VARIANT:=openssl
endef

define Package/libustream-ssl-dev/install
	$(INSTALL_DIR) $(1)/usr/include/libubox
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/include/libubox/ustream-ssl.h $(1)/usr/include/libubox/
endef

define Package/libustream-wolfssl-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=ustream SSL Library (wolfssl development files)
  DEPENDS:=+libustream-wolfssl +libubox-dev +libwolfssl-dev
  VARIANT:=wolfssl
endef

define Package/libustream-mbedtls-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=ustream SSL Library (mbedtls development files)
  DEPENDS:=+libustream-mbedtls +libubox-dev +libmbedtls-dev
  VARIANT:=mbedtls
endef

ifeq ($(BUILD_VARIANT),wolfssl)
  NATIVE_EXTRA_CPPFLAGS += -I/usr/include/wolfssl
  CMAKE_OPTIONS += -DWOLFSSL=on
endif
ifeq ($(BUILD_VARIANT),mbedtls)
  CMAKE_OPTIONS += -DMBEDTLS=on
endif

define Package/libustream/default/install
	$(INSTALL_DIR) $(1)/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/libustream-ssl.so $(1)/lib/
endef

Package/libustream-openssl-dev/install = $(Package/libustream-ssl-dev/install)
Package/libustream-openssl/install = $(Package/libustream/default/install)
Package/libustream-wolfssl-dev/install = $(Package/libustream-ssl-dev/install)
Package/libustream-wolfssl/install = $(Package/libustream/default/install)
Package/libustream-mbedtls-dev/install = $(Package/libustream-ssl-dev/install)
Package/libustream-mbedtls/install = $(Package/libustream/default/install)

$(eval $(call BuildPackage,libustream-mbedtls))
$(eval $(call BuildPackage,libustream-wolfssl))
$(eval $(call BuildPackage,libustream-openssl))
$(eval $(call BuildPackage,libustream-openssl-dev))
$(eval $(call BuildPackage,libustream-mbedtls-dev))
$(eval $(call BuildPackage,libustream-wolfssl-dev))
