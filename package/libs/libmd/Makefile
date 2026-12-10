include $(TOPDIR)/rules.mk

PKG_NAME:=libmd
PKG_VERSION:=1.2.0
PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),1)

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://archive.hadrons.org/software/libmd/
PKG_HASH:=ac15ffb8430502fbaccdec66c5a82ee0eab0b0f36220df56710feadfeb13d0a0

PKG_LICENSE:=BSD-3-Clause
PKG_LICENSE_FILES:=COPYING

PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1

include $(INCLUDE_DIR)/package.mk

TARGET_CFLAGS += $(FPIC)

CONFIGURE_ARGS += \
	--enable-static

define Package/libmd
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=Message Digest functions from BSD systems
  ABI_VERSION:=0
endef

define Package/libmd/description
  This library provides message digest functions found on BSD systems either
  on their libc or libmd libraries and lacking on others like GNU systems,
  thus making it easier to port projects with strong BSD origins, without
  needing to embed the same code over and over again on each project.
endef

define Package/libmd-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for libmd
  DEPENDS:=+libmd
  EXTRA_DEPENDS:=libmd0 (=$(PKG_VERSION)-r$(PKG_RELEASE))
endef

NATIVE_CONFIGURE_ARGS += \
	--enable-shared \
	--disable-static

define Package/libmd/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libmd.so.* $(1)/usr/lib/
endef

define Package/libmd-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/* $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libmd.so $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/libmd*.pc $(1)/usr/lib/pkgconfig/
endef

$(eval $(call BuildPackage,libmd))
$(eval $(call BuildPackage,libmd-dev))
