# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=bindgen-cli
PKG_VERSION:=0.73.2
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION)-vendor.tar.zst
PKG_SOURCE_URL:=@OPENWRT
PKG_SOURCE_PROTO:=cargo-vendor-crate
PKG_VENDOR_HASH:=5622e043625b6d1f32c84f53699690a44d1419e657879de26eb252699f5ebb7c
PKG_HASH:=344dc1b59d2cdb9c8795c5f2fad5d813dd40fc7ee725876097a3c259a06e2807
PKG_LICENSE:=BSD-3-Clause
PKG_LICENSE_FILES:=LICENSE

NATIVE_DEV_DEPENDS:=llvm-dev

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/rust-package.mk

define Package/rust-bindgen
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Generate Rust bindings for C and C++ headers
  URL:=https://rust-lang.github.io/rust-bindgen/
  DEPENDS:=$(RUST_PKG_DEPENDS) +libclang +clang
endef

$(eval $(call RustBinPackage,rust-bindgen))
$(eval $(call BuildPackage,rust-bindgen))
