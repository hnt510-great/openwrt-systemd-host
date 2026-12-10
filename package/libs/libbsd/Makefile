include $(TOPDIR)/rules.mk

PKG_NAME:=libbsd
PKG_VERSION:=0.12.2
PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),1)

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://libbsd.freedesktop.org/releases
PKG_HASH:=b88cc9163d0c652aaf39a99991d974ddba1c3a9711db8f1b5838af2a14731014

PKG_LICENSE:=BSD-4-Clause
PKG_LICENSE_FILES:=COPYING
PKG_CPE_ID:=cpe:/a:freedesktop:libbsd

PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
PKG_BUILD_DEPENDS := libmd

include $(INCLUDE_DIR)/package.mk

define Package/libbsd
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=common BSD library
  ABI_VERSION:=0
DEPENDS:=+libmd
endef

define Package/libbsd-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for libbsd
  DEPENDS:=+libbsd +libmd-dev
  EXTRA_DEPENDS:=libbsd0 (=$(PKG_VERSION)-r$(PKG_RELEASE))
endef

NATIVE_DEV_DEPENDS:=libmd-dev
NATIVE_EXTRA_CFLAGS:=-D_LARGEFILE64_SOURCE
NATIVE_CONFIGURE_ARGS += \
	--enable-shared \
	--disable-static

define Build/Configure
	$(SED) 's,GROUP($$(runtimelibdir)/$$$$soname,GROUP($$$$soname,g' $(PKG_BUILD_DIR)/src/Makefile.in
	touch $(PKG_BUILD_DIR)/src/Makefile.in
	$(call Build/Configure/Default,)
endef

define Package/libbsd-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/* $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libbsd.so $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/libbsd-ctor.a $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/libbsd*.pc $(1)/usr/lib/pkgconfig/
endef

define Package/libbsd/description
 This library provides useful functions commonly found on BSD systems, and lacking on others like GNU systems, thus making it easier to port projects with strong BSD origins, without needing to embed the same code over and over again on each project.
endef

TARGET_CFLAGS += -D_LARGEFILE64_SOURCE

define Package/libbsd/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libbsd.so.* $(1)/usr/lib/
endef

$(eval $(call BuildPackage,libbsd))
$(eval $(call BuildPackage,libbsd-dev))
