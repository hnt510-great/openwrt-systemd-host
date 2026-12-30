include $(TOPDIR)/rules.mk
include ../libxcrypt-common.mk

PKG_NAME:=libxcrypt
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_SOURCE_NAME)-$(PKG_VERSION)

include $(INCLUDE_DIR)/package.mk

define Package/libxcrypt
$(Package/libxcrypt/Default)
  SECTION:=devel
  CATEGORY:=Development
  TITLE+= (static archives)
endef

define Package/libxcrypt/description
  libxcrypt is a modern library for one-way hashing of passwords. It supports
  a wide variety of both modern and historical hashing methods: yescrypt,
  gost-yescrypt, scrypt, bcrypt, sha512crypt, sha256crypt, md5crypt, SunMD5,
  sha1crypt, NT, bsdicrypt, bigcrypt, and descrypt. It provides the traditional
  Unix crypt and crypt_r interfaces, as well as a set of extended interfaces
  pioneered by Openwall Linux, crypt_rn, crypt_ra, crypt_gensalt,
  crypt_gensalt_rn, and crypt_gensalt_ra.
endef

NATIVE_TOOL_DEPENDS:=perl

NATIVE_CONFIGURE_ARGS += \
	--libdir=/usr/lib/libxcrypt \
	--includedir=/usr/include/libxcrypt \
	--enable-static \
	--with-pic \
	--enable-year2038 \
	--disable-xcrypt-compat-files \
	--disable-shared \
	--disable-failure-tokens \
	--disable-obsolete-api \
	--enable-hashes=solaris

define Package/libxcrypt/install
	$(INSTALL_DIR) $(1)/usr/lib/libxcrypt
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libxcrypt/libcrypt.a $(1)/usr/lib/libxcrypt/
endef

define Package/libxcrypt-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Static libxcrypt with Solaris hash support
  DEPENDS:=+libxcrypt
endef

define Package/libxcrypt-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/libxcrypt $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libxcrypt/pkgconfig/libxcrypt.pc $(1)/usr/lib/pkgconfig/
endef

$(eval $(call BuildPackage,libxcrypt))
$(eval $(call BuildPackage,libxcrypt-dev))
