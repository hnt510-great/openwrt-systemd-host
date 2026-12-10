# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/rust-values.mk

PKG_NAME:=rust-toolchain
PKG_VERSION:=$(RUST_VERSION)
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

# Keep the aggregate separate from the compiler source package so the
# ecosystem tools can depend on the compiler without a build-graph cycle.
define Package/rust-toolchain
  SECTION:=lang
  CATEGORY:=Languages
  SUBMENU:=Rust
  TITLE:=Native Rust development toolchain
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +rust +cargo +rust-std +rust-src +RUST_PREFER_DYNAMIC:libstd-rust \
	+RUST_BUILD_CLIPPY:rust-clippy +RUST_BUILD_RUSTFMT:rustfmt +RUST_BUILD_LLVM_TOOLS:rust-llvm-tools \
	+BUILD_BINDGEN:rust-bindgen +USE_CBINDGEN:cbindgen +USE_CORROSION:corrosion +RUST_SCCACHE:sccache
endef

define Build/Configure
endef

define Build/Compile
endef

Package/rust-toolchain/install:=:

$(eval $(call BuildPackage,rust-toolchain))
