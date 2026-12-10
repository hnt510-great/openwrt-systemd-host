# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=cbindgen
PKG_VERSION:=0.29.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION)-vendor.tar.zst
PKG_SOURCE_URL:=@OPENWRT
PKG_SOURCE_PROTO:=cargo-vendor-crate
PKG_VENDOR_HASH:=2ecb53484c9c167ba674026b656d8a27d7657a58e6066aa902bfb1a4aa00ae20
PKG_HASH:=0d0fa1e4746d75023a6bd15829aceefcc881c186b678240c29146a0cd99fe00d
PKG_LICENSE:=MPL-2.0
PKG_LICENSE_FILES:=LICENSE

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/rust-package.mk

define Package/cbindgen
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Generate C and C++ headers from Rust crates
  URL:=https://github.com/mozilla/cbindgen
  DEPENDS:=$(RUST_PKG_DEPENDS) +cargo
endef

$(eval $(call RustBinPackage,cbindgen))
$(eval $(call BuildPackage,cbindgen))
