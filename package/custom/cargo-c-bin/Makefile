include $(TOPDIR)/rules.mk

PKG_NAME:=cargo-c-bin
PKG_VERSION:=0.10.29
PKG_RELEASE:=1
PKG_SOURCE:=cargo-c-$(PKG_VERSION)-x86_64-linux-musl.tar.gz
PKG_SOURCE_URL:=https://github.com/lu-zero/cargo-c/releases/download/v$(PKG_VERSION)/cargo-c-x86_64-unknown-linux-musl.tar.gz?
PKG_HASH:=b621c9f200d7bdf7dfaba4e38c167e9c324f0632f01fa8ebf48db5a810b62355
PKG_LICENSE:=MIT
PKG_UNPACK = $(TAR) -xf $(DL_DIR)/$(PKG_SOURCE) -C $(PKG_BUILD_DIR)

include $(INCLUDE_DIR)/package.mk

define Package/cargo-c-bin
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Official cargo-c prebuilt tools (Linux x86_64)
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +cargo
  CONFLICTS:=cargo-c
endef

define Build/Configure
endef

define Build/Compile
endef

define Package/cargo-c-bin/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/cargo-c{api,build,install,test} $(1)/usr/bin/
endef

$(eval $(call BuildPackage,cargo-c-bin))
