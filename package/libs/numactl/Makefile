# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=numactl
PKG_VERSION:=2.0.19
PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),1)
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://github.com/numactl/numactl/releases/download/v$(PKG_VERSION)
PKG_HASH:=f2672a0381cb59196e9c246bf8bcc43d5568bc457700a697f1a1df762b9af884
PKG_LICENSE:=LGPL-2.1-only
PKG_LICENSE_FILES:=LICENSE.LGPL2.1
PKG_BUILD_PARALLEL:=1
PKG_INSTALL:=1

include $(INCLUDE_DIR)/package.mk

define Package/libnuma
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=NUMA memory policy library
  ABI_VERSION:=1
endef

define Package/libnuma-dev
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=NUMA development files
  DEPENDS:=+libnuma
  EXTRA_DEPENDS:=libnuma1 (=$(PKG_VERSION)-r$(PKG_RELEASE))
endef

define Package/libnuma/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libnuma.so.1* $(1)/usr/lib/
endef

define Package/libnuma-dev/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/include $(1)/usr/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/{libnuma.so,pkgconfig} $(1)/usr/lib/
endef

$(eval $(call BuildPackage,libnuma))
$(eval $(call BuildPackage,libnuma-dev))
