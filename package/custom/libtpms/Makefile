include $(TOPDIR)/rules.mk

PKG_NAME:=libtpms
PKG_VERSION:=0.10.3
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/stefanberger/libtpms/tar.gz/refs/tags/v$(PKG_VERSION)?
PKG_HASH:=624b1bb12f0c491c1bcad7ea5255997a3b2620a05daae3d6ad0f803891cb4723
PKG_LICENSE:=BSD-3-Clause
PKG_LICENSE_FILES:=LICENSE
PKG_INSTALL:=1
PKG_FIXUP:=autoreconf
PKG_BUILD_PARALLEL:=1

NATIVE_DEV_DEPENDS:=libopenssl-dev

include $(INCLUDE_DIR)/package.mk

define Package/libtpms
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=TPM 1.2 and TPM 2.0 emulation library
  URL:=https://github.com/stefanberger/libtpms
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +libopenssl +@OPENSSL_WITH_CAMELLIA
endef

define Package/libtpms/description
  Library providing the TPM 1.2 and TPM 2.0 software emulation used by swtpm
  to give virtual machines a virtual TPM.
endef

# glibc's C23 const-preserving strstr trips upstream's -Werror.
NATIVE_EXTRA_CFLAGS += -Wno-error=discarded-qualifiers

NATIVE_CONFIGURE_ARGS += \
	--disable-static \
	--with-openssl \
	--with-tpm2 \
	--disable-hardening

define Package/libtpms/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libtpms.so.* $(1)/usr/lib/
endef

define Package/libtpms-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for libtpms
  DEPENDS:=+libtpms
endef

define Package/libtpms-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/libtpms $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libtpms.so $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/libtpms.pc $(1)/usr/lib/pkgconfig/
endef

$(eval $(call BuildPackage,libtpms))
$(eval $(call BuildPackage,libtpms-dev))
