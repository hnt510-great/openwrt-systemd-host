# SPDX-License-Identifier: GPL-2.0-only
#
# Copyright (C) 2023 Luca Barbato and Donald Hoskins

# Variables (all optional) to be set in package Makefiles:
#
# RUST_PKG_FEATURES - list of options, default empty
#
#   Space or comma separated list of features to activate
#
#   e.g. RUST_PKG_FEATURES:=enable-foo,with-bar
#
#
# RUST_PKG_LOCKED - Assert that `Cargo.lock` will remain unchanged
#                   (Enabled by default)
#
#   Disable it if you want to have up-to-date dependencies
#
#   e.g. RUST_PKG_LOCKED:=0


ifeq ($(origin RUST_INCLUDE_DIR),undefined)
  RUST_INCLUDE_DIR:=$(dir $(lastword $(MAKEFILE_LIST)))
endif
include $(RUST_INCLUDE_DIR)/rust-values.mk

ifeq ($(NATIVE_BUILD),1)

ifeq ($(strip $(PKG_BUILD_PARALLEL)),)
  PKG_BUILD_PARALLEL:=1
endif
NATIVE_TOOL_DEPENDS += rust cargo rust-std $(if $(filter-out sccache,$(PKG_NAME)),RUST_SCCACHE:sccache)
PKG_CONFIG_DEPENDS += $(RUST_PKG_CONFIG_DEPENDS)
NATIVE_CARGO_FLAGS_KEY = profile=$(CARGO_PKG_PROFILE),features=$(RUST_PKG_FEATURES),dynamic=$(RUST_LIBSTD_DYNAMIC),panic=$(RUST_RELEASE_PANIC),flags=$(CARGO_RUSTFLAGS),path=$(MAKE_PATH)

CARGO_PKG_PROFILE ?= release
CARGO_RUSTFLAGS += -Clinker=/usr/bin/gcc -Clinker-features=-lld \
	--remap-path-prefix=/work/src=$(notdir $(PKG_BUILD_DIR)) \
	$(if $(filter 1,$(RUST_LIBSTD_DYNAMIC)),-Cprefer-dynamic) \
	$(if $(CONFIG_RUST_PANIC_IMMEDIATE_ABORT),--sysroot=$(RUST_ABORT_SYSROOT) -Zunstable-options -Cpanic=immediate-abort)

# The ordinary shared std already contains the unwinding panic runtime.
RUST_RELEASE_PANIC = $(if $(and $(filter 1,$(RUST_LIBSTD_DYNAMIC)),$(if $(CONFIG_RUST_PANIC_IMMEDIATE_ABORT),,y)),unwind)

# Cargo does not forward the active native linker policy from LDFLAGS to rustc.
# Pass it to the target crates, along with the recipe-specific Rust flags.
define Build/Compile/Cargo/Default
	+$(NATIVE_PKG_RUN) $(RUST_NATIVE_ENV) $(if $(MAKE_JOBSERVER),--jobserver-auth="$(MAKE_JOBSERVER)") \
		--env 'RUSTFLAGS=$(CARGO_RUSTFLAGS)' \
		$(if $(CONFIG_RUST_PANIC_IMMEDIATE_ABORT),--env RUSTC_BOOTSTRAP=1) \
		$(if $(filter 1,$(RUST_LIBSTD_DYNAMIC)),--env CARGO_PROFILE_RELEASE_LTO=false) \
		$(if $(RUST_RELEASE_PANIC),--env CARGO_PROFILE_RELEASE_PANIC=$(RUST_RELEASE_PANIC)) \
		--env CARGO_PROFILE_RELEASE_DEBUG=$(if $(CONFIG_DEBUG),true,false) \
		--env CARGO_PROFILE_RELEASE_OPT_LEVEL=$(if $(CONFIG_DEBUG),0,3) \
		$(if $(and $(CONFIG_RUST_SCCACHE),$(filter-out sccache,$(PKG_NAME))),\
			--env RUSTC_WRAPPER=/usr/bin/sccache \
			--env SCCACHE_SERVER_UDS=/tmp/openwrt-sccache.sock \
			--env "SCCACHE_DIR=$(or $(call qstrip,$(CONFIG_RUST_SCCACHE_DIR)),/work/build/.sccache)") \
		-- /usr/bin/bash -ec '\
			for flag in $$$$LDFLAGS; do RUSTFLAGS="$$$$RUSTFLAGS -Clink-arg=$$$$flag"; done; \
			export RUSTFLAGS; \
			cd "$$$$1"; shift; \
			exec "$(CARGO)" "$$$$@"' cargo /work/src/$(or $(strip $(1)),$(strip $(MAKE_PATH))) \
		$(3) --target $(RUSTC_TARGET_ARCH) --profile $(CARGO_PKG_PROFILE) --offline --locked \
		$(if $(strip $(RUST_PKG_FEATURES)),--features "$(strip $(RUST_PKG_FEATURES))") \
		$(if $(MAKE_JOBSERVER),,-j$(NATIVE_PKG_JOBS)) $(2)
endef

define Build/Compile/Cargo
	$(call Build/Compile/Cargo/Default,$(1),$(2),install --root /work/destdir --path .)
endef

define Build/Compile/Cargo/Build
	$(call Build/Compile/Cargo/Default,$(1),$(2),build --manifest-path Cargo.toml)
endef

else

RUST_PKG_LOCKED ?= 1
PKG_BUILD_DEPENDS += $(RUST_PKG_BUILD_DEPENDS)
PKG_CONFIG_DEPENDS += $(RUST_PKG_CONFIG_DEPENDS)

ifeq ($(strip $(PKG_BUILD_PARALLEL)),)
  PKG_BUILD_PARALLEL:=1
endif

CARGO_PKG_VARS= \
	$(CARGO_PKG_CONFIG_VARS) \
	CC=$(TARGET_CC_NOCACHE) \
	HOST_CC=$(HOSTCC_NOCACHE) \
	CXX=$(TARGET_CXX_NOCACHE) \
	HOST_CXX=$(HOSTCXX_NOCACHE) \
	MAKEFLAGS="$(PKG_JOBS)"

CARGO_PKG_ARGS = $(if $(PKG_SKIP_DOWNLOAD),,--offline)

ifeq ($(strip $(RUST_PKG_LOCKED)),1)
  CARGO_PKG_ARGS += --locked
endif

# $(1) path within PKG_BUILD_DIR (optional, defaults to MAKE_PATH)
# $(2) additional arguments to cargo (optional)
#
# Cargo builds use --offline; packages must supply a vendor tarball with
# .cargo/config.toml pointing to vendor/.  Generate vendor tarballs with
# scripts/gen-cargo-vendor-tarball.sh.  A source tree override (git-src,
# USE_SOURCE_DIR) has no vendor tarball, so Cargo fetches the crates then.
define Build/Compile/Cargo/Default
	+cd "$(PKG_BUILD_DIR)/$(if $(strip $(1)),$(strip $(1)),$(strip $(MAKE_PATH)))" && \
	$(CARGO_PKG_VARS) \
	$(CARGO) $(3) -v \
		--target $(RUSTC_TARGET_ARCH) \
		--profile $(CARGO_PKG_PROFILE) \
		$(if $(strip $(RUST_PKG_FEATURES)),--features "$(strip $(RUST_PKG_FEATURES))") \
		$(if $(filter --jobserver%,$(PKG_JOBS)),,-j1) \
		$(CARGO_PKG_ARGS) \
		$(2)
endef

define Build/Compile/Cargo
	$(call Build/Compile/Cargo/Default,$(1),$(2),install --root $(PKG_INSTALL_DIR) --path .)
endef

define Build/Compile/Cargo/Build
	$(call Build/Compile/Cargo/Default,$(1),$(2),build --manifest-path Cargo.toml)
endef

endif # NATIVE_BUILD

define RustBinPackage
  ifndef Package/$(1)/install
    define Package/$(1)/install
	$$(INSTALL_DIR) $$(1)/usr/bin/
	$$(INSTALL_BIN) $$(PKG_INSTALL_DIR)/bin/* $$(1)/usr/bin/
    endef
  endif
endef

Build/Compile=$(call Build/Compile/Cargo)
