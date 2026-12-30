include $(TOPDIR)/rules.mk

PKG_NAME:=cbindgen-bin
PKG_VERSION:=0.29.4
PKG_RELEASE:=1
PKG_SOURCE:=cbindgen-$(PKG_VERSION)-linux-x86_64.bin
PKG_SOURCE_URL:=https://github.com/mozilla/cbindgen/releases/download/$(PKG_VERSION)/cbindgen-ubuntu22.04?
PKG_HASH:=27ac237e2ad3ffaffc8ecce0c03e3caa1d1b09e691906c3cb0967367ff6d783d
PKG_LICENSE:=MPL-2.0
PKG_UNPACK = cp $(DL_DIR)/$(PKG_SOURCE) $(PKG_BUILD_DIR)/cbindgen

include $(INCLUDE_DIR)/package.mk

define Package/cbindgen-bin
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Official Mozilla cbindgen prebuilt binary (Linux x86_64)
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +cargo +libgcc
  CONFLICTS:=cbindgen
endef

define Build/Configure
endef

define Build/Compile
endef

define Package/cbindgen-bin/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/cbindgen $(1)/usr/bin/
endef

$(eval $(call BuildPackage,cbindgen-bin))
