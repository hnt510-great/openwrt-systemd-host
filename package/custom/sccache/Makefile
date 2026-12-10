# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=sccache
PKG_VERSION:=0.18.0
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION)-vendor.tar.zst
PKG_SOURCE_URL:=@OPENWRT
PKG_SOURCE_PROTO:=cargo-vendor-crate
PKG_VENDOR_HASH:=ea97b1561fe9f059860e1631e41feecfa81117bcc7bf91c895b19f24a3187538
PKG_HASH:=763980f6d9369d3f5f91d3bebdefd2da334973b0d844b5fdd769197ba50dfa5a
PKG_LICENSE:=Apache-2.0
PKG_LICENSE_FILES:=LICENSE

NATIVE_DEV_DEPENDS:=libopenssl-dev
NATIVE_EXTRA_ENV:=OPENSSL_NO_VENDOR=1

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/rust-package.mk

define Package/sccache
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Compiler cache for Rust and C/C++
  URL:=https://github.com/mozilla/sccache
  DEPENDS:=$(RUST_PKG_DEPENDS)
endef

define Build/Compile
	$(call Build/Compile/Cargo,,--no-default-features)
endef

$(eval $(call RustBinPackage,sccache))
$(eval $(call BuildPackage,sccache))
