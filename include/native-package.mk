# SPDX-License-Identifier: GPL-2.0-only
#
# OpenWrt native userspace build adaptation layer (unified M5+ 6-component layout).
# Activated strictly when NATIVE_BUILD=1.

ifeq ($(NATIVE_BUILD),1)

ifndef __native_package_pre
__native_package_pre:=1

NATIVE_WORK_DIR ?= $(TOPDIR)/build_dir/native

# Recursive Make receives both values from the package target. A standalone
# query needs the same projection before evaluating PACKAGE_* conditions.
# Read only graph data, never include the dependency rules in a recipe.
ifeq ($(origin NATIVE_GRAPH_PROVIDERS),undefined)
  ifeq ($(strip $(DUMP)$(NATIVE_BOOTSTRAP_STAGE)$(NATIVE_KERNEL_PHASE)$(filter 1,$(NATIVE_ALLOW_M2_EXPERIMENTAL))),)
    ifneq ($(CURDIR),$(TOPDIR))
      native_graph_file := $(or $(PACKAGE_DEPS_FILE),$(NATIVE_WORK_DIR)/tmp/.packagedeps)
      ifneq ($(wildcard $(native_graph_file)),)
        native_graph_data := $(shell sed -En 's/^.* export NATIVE_GRAPH_(PACKAGES|PROVIDERS) := *//p' "$(native_graph_file)")
        NATIVE_GRAPH_PROVIDERS := $(filter dev:% tool:%,$(native_graph_data))
        NATIVE_GRAPH_PACKAGES ?= $(filter-out dev:% tool:%,$(native_graph_data)) $(NATIVE_EXTRA_PACKAGES)
      endif
    endif
  endif
endif

# rules.mk has already loaded the profile. Recipes can test CONFIG_PACKAGE_*
# immediately after that include, before their first BuildPackage. The graph
# adds build-only outputs as m, never overriding profile selections or the
# explicit package lists used to split a bootstrap installation. Both M3
# batches use a selective graph, just like the daily userspace build.
ifeq ($(strip $(DUMP)$(NATIVE_SELECT_PACKAGES)$(filter-out m3-wave1-bootstrap m3-wave1,$(NATIVE_BOOTSTRAP_STAGE))$(filter 1,$(NATIVE_BUILD_ALL_SUBPKGS))),)
  ifneq ($(CURDIR),$(TOPDIR))
    $(foreach p,$(if $(filter undefined,$(origin NATIVE_GRAPH_PACKAGES)),$(NATIVE_EXTRA_PACKAGES),$(NATIVE_GRAPH_PACKAGES)),\
      $(if $(filter y m,$(CONFIG_PACKAGE_$(p))),,$(eval CONFIG_PACKAGE_$(p):=m)))
  endif
endif

NATIVE_M2_DIR ?= $(TOPDIR)/build_dir/native-m2
NATIVE_ROOT_DIR ?= $(TOPDIR)/build_dir/native-root
NATIVE_ROOT_MANIFEST ?= $(TOPDIR)/build_dir/native-root.manifest.json
NATIVE_HOST_ROOT ?= $(TOPDIR)/build_dir/native-host
NATIVE_HOST_DIR ?= $(NATIVE_HOST_ROOT)/staging_dir/host
NATIVE_REPO_DIR ?= $(TOPDIR)/bin/systemd/packages/x86_64
NATIVE_REPO_LOCK ?= $(NATIVE_REPO_DIR)/.repo-index.flock
NATIVE_ELF_ABI_BOOTSTRAP_ROOT ?= $(NATIVE_M2_DIR)/m2-toolchain-root
NATIVE_FLAGS_PROFILE ?= default
NATIVE_JOBS ?= $(NPROC)
NATIVE_PKG_JOBS ?= $(NATIVE_JOBS)
NATIVE_AUTO_INDEX ?= 1
NATIVE_NINJA_INCREMENTAL ?= 1
NATIVE_CPP_CACHE ?= 1
NATIVE_EXPLAIN_REBUILD ?= 0

# Redirect all package build, staging, pkginfo, and tmp dirs into build_dir/native/
# and publish signed APKs into the unified repo bin/systemd/packages/x86_64/.
BUILD_DIR := $(NATIVE_WORK_DIR)/build_dir
STAGING_DIR := $(NATIVE_WORK_DIR)/staging_dir
STAGING_DIR_ROOT := $(NATIVE_WORK_DIR)/staging_root
PKG_INFO_DIR := $(STAGING_DIR)/pkginfo
# Include source and variant requests alongside conventional bootstrap outputs.
native_declared_dev_packages := $(file <$(PKG_INFO_DIR)/.native-dev-packages)
native_dev_packages = $(filter %-dev %-static %-headers $(native_declared_dev_packages),$(1))
PACKAGE_DIR := $(NATIVE_REPO_DIR)
PACKAGE_DIR_ALL := $(PACKAGE_DIR)
TMP_DIR := $(NATIVE_WORK_DIR)/tmp
export TMP_DIR
export TMPDIR := $(TMP_DIR)
CONFIGURE_CACHE_DIR :=
CONFIGURE_CACHE_BASE :=

# Always place APKs directly into $(PACKAGE_DIR) (single unified signed repo).
CONFIG_PER_FEED_REPO :=
CONFIG_AUTOREMOVE :=
CONFIG_CCACHE :=
CONFIG_USE_LTO :=
CONFIG_USE_GC_SECTIONS :=

# Bind host packaging tools strictly to audited build_dir/native-host/.
STAGING_DIR_HOST := $(NATIVE_HOST_DIR)
export STAGING_DIR_HOST
STAGING_DIR_HOSTPKG := $(NATIVE_WORK_DIR)/hostpkg
FAKEROOT := $(NATIVE_HOST_DIR)/bin/fakeroot
MKHASH := $(NATIVE_HOST_DIR)/bin/mkhash
export MKHASH
FILECMD := $(NATIVE_HOST_DIR)/bin/file
SED := $(NATIVE_HOST_DIR)/bin/sed -i -e
ESED := $(NATIVE_HOST_DIR)/bin/sed -E -i -e

BUILD_KEY_APK_SEC := $(or $(NATIVE_KEY_APK_SEC),$(NATIVE_HOST_ROOT)/keys/private-key.pem)
BUILD_KEY_APK_PUB := $(or $(NATIVE_KEY_APK_PUB),$(NATIVE_HOST_ROOT)/keys/public-key.pem)

GNU_TARGET_NAME := x86_64-openwrt-linux-gnu
REAL_GNU_TARGET_NAME := x86_64-openwrt-linux-gnu
GNU_HOST_NAME := x86_64-openwrt-linux-gnu

TARGET_CROSS :=
TOOLCHAIN_DIR :=
TOOLCHAIN_ROOT_DIR :=
TOOLCHAIN_BIN_DIRS :=
TOOLCHAIN_INC_DIRS :=
TOOLCHAIN_LIB_DIRS :=
TARGET_CC :=
TARGET_CXX :=
TARGET_AR :=
TARGET_LD :=
TARGET_NM :=
TARGET_RANLIB :=
TARGET_CC_NOCACHE :=
TARGET_CXX_NOCACHE :=
HOSTCC :=
HOSTCXX :=
HOSTCC_NOCACHE :=
HOSTCXX_NOCACHE :=
PKG_CONFIG :=
BISON_PKGDATADIR :=
HOST_GNULIB_SRCDIR :=
M4 :=
unexport TARGET_CC_NOCACHE TARGET_CXX_NOCACHE HOSTCC_NOCACHE HOSTCXX_NOCACHE
unexport PKG_CONFIG BISON_PKGDATADIR HOST_GNULIB_SRCDIR M4 GCC_HONOUR_COPTS
TARGET_PATH := $(NATIVE_HOST_DIR)/bin:/usr/bin:/bin
TARGET_PATH_PKG := $(NATIVE_HOST_DIR)/bin:/usr/bin:/bin
export PATH := $(TARGET_PATH)

TARGET_CFLAGS :=
TARGET_CXXFLAGS :=
TARGET_CPPFLAGS :=
TARGET_LDFLAGS :=
EXTRA_CFLAGS :=
EXTRA_CXXFLAGS :=
EXTRA_CPPFLAGS :=
EXTRA_LDFLAGS :=

# Never allow cross TOOLCHAIN_DIR or cross staging_dir/* as ELF ABI bootstrap fallback.
ifneq ($(findstring staging_dir/toolchain-,$(NATIVE_ELF_ABI_BOOTSTRAP_ROOT))$(findstring staging_dir/target-,$(NATIVE_ELF_ABI_BOOTSTRAP_ROOT)),)
  $(error NATIVE_ELF_ABI_BOOTSTRAP_ROOT must not point to cross staging_dir/toolchain-* or staging_dir/target-*: $(NATIVE_ELF_ABI_BOOTSTRAP_ROOT))
endif
ELF_ABI_BOOTSTRAP_ROOT := $(NATIVE_ELF_ABI_BOOTSTRAP_ROOT)

ifeq ($(CONFIG_NO_STRIP),)
  STRIP := strip $(call qstrip,$(CONFIG_STRIP_ARGS))
  RSTRIP = \
    export CROSS="" \
		$(if $(PKG_BUILD_ID),KEEP_BUILD_ID=1) \
		$(if $(CONFIG_KERNEL_KALLSYMS),NO_RENAME=1) \
		$(if $(CONFIG_KERNEL_PROFILING),KEEP_SYMBOLS=1); \
    NM="nm" \
    STRIP="$(STRIP)" \
    STRIP_KMOD="$(SCRIPT_DIR)/strip-kmod.sh" \
    PATCHELF="$(NATIVE_HOST_DIR)/bin/patchelf" \
    $(SCRIPT_DIR)/rstrip.sh
else
  STRIP := :
  RSTRIP := :
endif

else # __native_package_pre already loaded -> post-phase after package-defaults/pack

# Expand the newline after Build/CoreTargets is evaluated. Give each hook
# its own recipe line so a later hook cannot mask an earlier failure.
sep = $$(newline)

NATIVE_DAILY_USERSPACE = $(if $(NATIVE_BOOTSTRAP_STAGE),,$(if $(filter 1,$(NATIVE_ALLOW_M2_EXPERIMENTAL)),,1))
ifeq ($(NATIVE_DAILY_USERSPACE),1)
  # Use the cold build's recipe epoch even after unpack creates version.date.
  # Build-order fixes may need to retain a release's embedded resource date.
  # A new upstream version or recipe release automatically drops the pin.
  PKG_SOURCE_DATE_EPOCH = $(if $(DUMP),,$(or $(PKG_SOURCE_DATE_EPOCH/$(PKG_VERSION)-r$(PKG_RELEASE)),$(call source_date_epoch,$(CURDIR))))
endif
NATIVE_BUILD_DIR ?= $(PKG_BUILD_DIR)
NATIVE_PREFIX_MAP_PKG ?= $(PKG_NAME)$(if $(PKG_VERSION),-$(PKG_VERSION))
# Match PKG_INSTALL_STAMP. Different recipes can share the upstream PKG_NAME
# (for example Lua 5.1 and 5.4), but must never share flags or overlays.
NATIVE_STATE_NAME := $(if $(NATIVE_DAILY_USERSPACE),$(or $(PKG_DIR_NAME),$(PKG_NAME)),$(PKG_NAME))
NATIVE_PKG_STATE_DIR := $(NATIVE_WORK_DIR)/pkg-state/$(NATIVE_STATE_NAME)$(if $(BUILD_VARIANT),-$(BUILD_VARIANT))
ifneq ($(NATIVE_STATE_NAME),$(PKG_NAME))
  NATIVE_LEGACY_STATE_DIR := $(NATIVE_WORK_DIR)/pkg-state/$(PKG_NAME)$(if $(BUILD_VARIANT),-$(BUILD_VARIANT))
endif
NATIVE_OVERLAY_DIR := $(NATIVE_PKG_STATE_DIR)/overlay
NATIVE_OVERLAY_SYNCED := $(NATIVE_OVERLAY_DIR)/.synced
NATIVE_OVERLAY_INSTALLED := $(NATIVE_OVERLAY_DIR)/.installed
NATIVE_OVERLAY_SPEC_STAMP := $(NATIVE_OVERLAY_DIR)/spec.stamp
NATIVE_OVERLAY_DEPS_FILE := $(NATIVE_OVERLAY_DIR)/dev-closure.d
NATIVE_FLAGS_STAMP := $(NATIVE_PKG_STATE_DIR)/flags.stamp
# Old workspaces only have the full compiler inventory.
NATIVE_COMPILER_STAMP := $(firstword $(wildcard $(NATIVE_WORK_DIR)/tmp/.compiler-inputs.stamp \
	$(NATIVE_WORK_DIR)/tmp/.compiler-inputs))
NATIVE_PUBLISH_STAMP := $(NATIVE_PKG_STATE_DIR)/published.stamp

# Native conditions use ! on a single symbol, && within a clause and ||
# between clauses. Keep tokens whitespace-free so DUMP retains every edge:
#   A&&B||!C:pkg
# @SYMBOL in the tool list names a Kconfig string of signed package names.
# scripts/package-metadata.pl validates the same grammar for graph generation.
native_dep_atom = $(if $(filter-out n,$(CONFIG_$(patsubst !%,%,$(1)))),\
	$(if $(filter !%,$(1)),,1),$(if $(filter !%,$(1)),1))
native_dep_clause = $(if $(strip $(foreach a,$(subst &&, ,$(1)),$(if $(strip $(call native_dep_atom,$(a))),,no))),,1)
native_dep_enabled = $(strip $(foreach c,$(subst ||, ,$(1)),$(call native_dep_clause,$(c))))
native_eval_dep = $(if $(filter @%,$(1)),\
	$(call qstrip,$(CONFIG_$(patsubst @%,%,$(1)))),\
	$(if $(findstring :,$(1)),\
		$(if $(call native_dep_enabled,$(firstword $(subst :, ,$(1)))),$(word 2,$(subst :, ,$(1)))),\
		$(1)))
native_provider = $(or $(patsubst $(1):$(2)=%,%,$(filter $(1):$(2)=%,$(NATIVE_GRAPH_PROVIDERS))),$(2))
native_resolve_deps = $(strip $(foreach name,$(foreach d,$(2),$(call native_eval_dep,$(d))),$(call native_provider,$(1),$(name))))
NATIVE_RESOLVED_DEV_DEPENDS = $(call native_resolve_deps,dev,$(NATIVE_DEV_DEPENDS) $(if $(BUILD_VARIANT),$(NATIVE_DEV_DEPENDS/$(BUILD_VARIANT))))
NATIVE_RESOLVED_TOOL_DEPENDS = $(call native_resolve_deps,tool,$(NATIVE_TOOL_DEPENDS) $(if $(BUILD_VARIANT),$(NATIVE_TOOL_DEPENDS/$(BUILD_VARIANT))))
# The previous overlay cannot tell us about a newly added or removed dependency.
# Track the selected graph separately from the payloads actually installed by APK.
native_dev_graph = $(sort $(NATIVE_RESOLVED_DEV_DEPENDS) \
	$(call native_dev_packages,$(call _dep_closure,$(NATIVE_RESOLVED_DEV_DEPENDS),)))
# Conditions that change the dependency requests are recipe configuration inputs.
native_dependency_conditions = $(foreach req,$(1),\
	$(if $(filter @%,$(req)),CONFIG_$(patsubst @%,%,$(req)),\
		$(if $(findstring :,$(req)),$(addprefix CONFIG_,$(subst !,,$(subst ||, ,$(subst &&, ,$(firstword $(subst :, ,$(req))))))))))
NATIVE_DEPENDENCY_CONFIG_VARS = $(if $(NATIVE_DAILY_USERSPACE),$(call native_dependency_conditions,$(NATIVE_DEV_DEPENDS) $(NATIVE_TOOL_DEPENDS) $(NATIVE_DEV_DEPENDS/$(BUILD_VARIANT)) $(NATIVE_TOOL_DEPENDS/$(BUILD_VARIANT))))

NATIVE_EFFECTIVE_CFLAGS = $(strip $(NATIVE_EXTRA_CFLAGS) $(NATIVE_EXTRA_CFLAGS_$(PKG_NAME)))
NATIVE_EFFECTIVE_CXXFLAGS = $(strip $(NATIVE_EXTRA_CXXFLAGS) $(NATIVE_EXTRA_CXXFLAGS_$(PKG_NAME)))
NATIVE_EFFECTIVE_CPPFLAGS = $(strip $(NATIVE_EXTRA_CPPFLAGS) $(NATIVE_EXTRA_CPPFLAGS_$(PKG_NAME)))
NATIVE_EFFECTIVE_LDFLAGS = $(strip $(NATIVE_EXTRA_LDFLAGS) $(NATIVE_EXTRA_LDFLAGS_$(PKG_NAME)))

# Suppress cross Build/Exports (STAGING_DIR, PKG_CONFIG_PATH, CONFIG_SITE, ACLOCAL_INCLUDE).
define Build/Exports/Native
  $(1) : export PATH=$$(TARGET_PATH_PKG)
  $(1) : export GIT_CEILING_DIRECTORIES:=$$(BUILD_DIR)
endef
Build/Exports=$(Build/Exports/Native)

# Inspect the final adapter selection, after package.mk. Keep the adapter
# files and recipe flags stable so an existing no-op stays a no-op.
native_ninja_cmake = $(and $(filter $(INCLUDE_DIR)/cmake.mk,$(MAKEFILE_LIST)),$(filter 1,$(PKG_USE_NINJA)))
native_ninja_subdir = $(strip $(if $(native_ninja_cmake),\
	$(filter openwrt-native-build openwrt-build build out/cmake build-openwrt-stock,$(CMAKE_BINARY_SUBDIR)),\
	$(if $(filter $(INCLUDE_DIR)/meson.mk,$(MAKEFILE_LIST)),$(filter openwrt-build,$(MESON_BUILD_SUBDIR)))))
# A launcher written at configure time needs the same private environment
# at compile and install time. Inspect unexpanded steps only. Protect line
# breaks while strip normalizes horizontal whitespace. Remove the padding
# on each side independently so adjacent and outer blank lines disappear.
# Double literal @ signs so they cannot stand for a space after "call".
native_ninja_split = $(subst |NL|, ,$(subst |NL|@,|NL|,$(subst @|NL|,|NL|,$(1))))
native_ninja_lines = $(if $(findstring |NL|,$(1)),,$(call native_ninja_split,\
	$(subst $(space),@,$(strip $(subst $(newline), |NL| ,$(subst @,@@,$(1)))))))
# Only literal arguments can be checked without evaluating the recipe.
# Strip allowed characters from the argument, leaving any nested Make
# expression, extra closing parenthesis or shell operator visible.
$(eval native_ninja_nonliteral = $(call __tr_template,$(chars_lower) $(chars_upper) 0 1 2 3 4 5 6 7 8 9 @ / . : = + - _))
native_ninja_literal_call = $(and $(filter $(1),$(2)),\
	$(if $(call native_ninja_nonliteral,$(patsubst $(1),%,$(2))),,1))
# A call inside a multiline Make expression need not execute. The first
# line cannot be inside one. A final bare call cannot be nested either:
# a surrounding function would still need a closing parenthesis or brace.
# A second adapter line cannot be excused by a valid first or last one.
native_ninja_wrapper = $(and \
	$(if $(strip $(foreach cmd,cmake meson ninja,$(findstring $(cmd),$(3)))),,1),\
	$(filter 1,$(words $(foreach line,$(3),$(findstring Build/$(1)/,$(line))))),\
	$(or $(filter $$(call@Build/$(1)/$(2)) $$(call@Build/$(1)/$(2),),$(firstword $(3)) $(lastword $(3))),\
		$(call native_ninja_literal_call,$$(call@Build/$(1)/$(2),%),$(firstword $(3)))))
# Match the public adapter's argv boundaries in ninja_state.prepare_command.
# CMake takes -B immediately after its source, Meson ends in BUILD SOURCE.
native_ninja_cmake_setup = cmake -S /work/src$$(if $$(CMAKE_SOURCE_SUBDIR),/$$(CMAKE_SOURCE_SUBDIR)) -B /work/src/$$(CMAKE_BINARY_SUBDIR)
native_ninja_meson_dirs = $(filter %@/work/src/$$(MESON_BUILD_SUBDIR)@/work/src,\
	$(subst $(space),@,$(strip $(value Build/Configure/Meson))))
native_ninja_step = $(and \
	$(call native_ninja_wrapper,$(1),$(2),$(call native_ninja_lines,$(value Build/$(1)))),\
	$(if $(findstring $(newline),$(value Build/$(1)/$(2))),,1),\
	$(filter $$(NATIVE_PKG_RUN) +$$(NATIVE_PKG_RUN),$(firstword $(value Build/$(1)/$(2)))),\
	$(findstring -- /usr/bin/$(3)$(space),$(strip $(value Build/$(1)/$(2)))$(space)))
native_ninja_steps = $(and \
	$(call native_ninja_step,Configure,$(1),$(2)),\
	$(call native_ninja_step,Compile,$(1),ninja -C /work/src/$$($(3))),\
	$(if $(strip $(value Build/Install)),$(call native_ninja_step,Install,$(1),ninja -C /work/src/$$($(3))),1))
native_ninja_workspace = $(and $(native_daily_inputs),$(NATIVE_OVERLAY_TICKET),$(filter $(PKG_BUILD_DIR),$(NATIVE_BUILD_DIR)),\
	$(if $(strip $(NATIVE_RO_SRC)$(NATIVE_EXTRA_RO_BINDS)$(NATIVE_REPACK_ONLY)$(USE_SOURCE_DIR)$(USE_GIT_SRC_CHECKOUT)),,1),$(native_ninja_subdir))
native_ninja = $(and $(native_ninja_workspace),$(strip $(if $(native_ninja_cmake),\
	$(call native_ninja_steps,Default,$(native_ninja_cmake_setup),CMAKE_BINARY_SUBDIR),\
	$(and $(native_ninja_meson_dirs),$(call native_ninja_steps,Meson,meson setup,MESON_BUILD_SUBDIR)))),$(native_ninja_subdir))
native_ninja_incremental = $(and $(filter 1,$(NATIVE_NINJA_INCREMENTAL)),$(native_ninja))
native_ninja_tool = $(and $(filter 1,$(NATIVE_CPP_CACHE)),$(native_ninja),$(filter sccache,$(NATIVE_CPP_CACHE_TOOL)))
# A recipe that switched to a custom command may still have a cached launcher.
native_ninja_launcher = $(and $(native_ninja_workspace),$(wildcard $(PKG_BUILD_DIR)/$(native_ninja_workspace)/.openwrt-sccache))
native_overlay_required = $(strip $(NATIVE_RESOLVED_DEV_DEPENDS) $(NATIVE_RESOLVED_TOOL_DEPENDS) $(native_ninja_tool))

ifeq ($(NATIVE_BOOTSTRAP_STAGE),)
NATIVE_SANDBOX_ARGS = \
	--root-dir "$(NATIVE_ROOT_DIR)" \
	--root-manifest "$(NATIVE_ROOT_MANIFEST)" \
	$(if $(native_overlay_required),--overlay-dir "$(NATIVE_OVERLAY_DIR)")
else
NATIVE_SANDBOX_ARGS = --stage "$(NATIVE_BOOTSTRAP_STAGE)" --seed-dir "$(NATIVE_BOOTSTRAP_SEED)" \
	$(if $(NATIVE_BOOTSTRAP_UPPER),--overlay-upper "$(NATIVE_BOOTSTRAP_UPPER)",\
		$(if $(strip $(NATIVE_RESOLVED_DEV_DEPENDS) $(NATIVE_RESOLVED_TOOL_DEPENDS)),--overlay-upper "$(NATIVE_OVERLAY_DIR)/upper"))
endif

NATIVE_PKG_RUN = python3 "$(SCRIPT_DIR)/native-pkg.py" \
	--repo "$(TOPDIR)" \
	$(NATIVE_SANDBOX_ARGS) \
	$(if $(DOTCONFIG),--config "$(DOTCONFIG)") \
	--profile "$(NATIVE_FLAGS_PROFILE)" \
	--prefix-map-pkg "$(NATIVE_PREFIX_MAP_PKG)" \
	--src-dir "$(PKG_BUILD_DIR)" \
	--build-dir "$(NATIVE_BUILD_DIR)" \
	--destdir "$(PKG_INSTALL_DIR)" \
	$(if $(filter 1,$(NATIVE_RO_SRC)),--ro-src) \
	$(foreach b,$(NATIVE_EXTRA_RO_BINDS),--extra-ro-bind "$(b)") \
	$(if $(NATIVE_EFFECTIVE_CFLAGS),--extra-cflags="$(NATIVE_EFFECTIVE_CFLAGS)") \
	$(if $(NATIVE_EFFECTIVE_CXXFLAGS),--extra-cxxflags="$(NATIVE_EFFECTIVE_CXXFLAGS)") \
	$(if $(NATIVE_EFFECTIVE_CPPFLAGS),--extra-cppflags="$(NATIVE_EFFECTIVE_CPPFLAGS)") \
	$(if $(NATIVE_EFFECTIVE_LDFLAGS),--extra-ldflags="$(NATIVE_EFFECTIVE_LDFLAGS)") \
	$(if $(NATIVE_EXTRA_ENV),--env-list '$(subst ','\'',$(NATIVE_EXTRA_ENV))') \
	$(NATIVE_EXTRA_ENV_ARGS) \
	--env "SOURCE_DATE_EPOCH=$(PKG_SOURCE_DATE_EPOCH)"

NATIVE_CONFIGURE_NLS ?= --disable-nls
NATIVE_CONFIGURE_ARGS ?= \
	--build=x86_64-openwrt-linux-gnu \
	--host=x86_64-openwrt-linux-gnu \
	--prefix=/usr \
	--libdir=/usr/lib \
	--sysconfdir=/etc \
	$(NATIVE_CONFIGURE_NLS)

native_ninja_begin = python3 -B "$(SCRIPT_DIR)/native-ninja.py" --state "$(NATIVE_PKG_STATE_DIR)" \
	--source "$(PKG_BUILD_DIR)" --binary "$(native_ninja_workspace)" \
	--prepared "$(STAMP_PREPARED)" --configured "$(STAMP_CONFIGURED)" \
	--epoch "$(PKG_SOURCE_DATE_EPOCH)" --root-manifest "$(NATIVE_ROOT_MANIFEST)" \
	$(if $(NATIVE_COMPILER_STAMP),--compiler "$(NATIVE_COMPILER_STAMP)") \
	$(if $(native_ninja_incremental),--incremental) $(if $(native_ninja_tool),--cache) \
	$(if $(filter 1,$(NATIVE_EXPLAIN_REBUILD)),--explain)

define Native/CleanBeforeReconfigure
	$(if $(or $(native_ninja_launcher),$(and $(native_ninja),$(or $(native_ninja_incremental),$(native_ninja_tool),$(filter 1,$(NATIVE_EXPLAIN_REBUILD))))),\
		$(native_ninja_begin) --triggers "$$(notdir $$?)" \
			$$(if $$(filter-out %.dev-hash FORCE,$$?),,$$(if $$(strip $$?),--dev-only)),\
		$(if $(and $(native_daily_inputs),$(filter 1,$(NATIVE_EXPLAIN_REBUILD))),@echo "native-ninja: $(NATIVE_STATE_NAME) $(if $(native_ninja),disabled,unsupported-builder)"))
	$(if $(native_ninja),rm -rf "$(PKG_INSTALL_DIR)")
	if [ -f "$(STAMP_BUILT)" ] || [ -f "$(NATIVE_PKG_STATE_DIR)/configured.seen" ] || [ -d "$(PKG_BUILD_DIR)/openwrt-build" ] || [ -d "$(PKG_BUILD_DIR)/openwrt-native-build" ]; then \
		rm -rf $(if $(native_ninja),,"$(PKG_INSTALL_DIR)") "$(PKG_BUILD_DIR)/openwrt-build" "$(PKG_BUILD_DIR)/openwrt-native-build"; \
		if [ "$(NATIVE_BUILD_DIR)" != "$(PKG_BUILD_DIR)" ]; then \
			rm -rf "$(NATIVE_BUILD_DIR)" && mkdir -p "$(NATIVE_BUILD_DIR)"; \
		elif [ -f "$(PKG_BUILD_DIR)/Makefile" ]; then \
			stmp=$$$$(mktemp -d); \
			for f in "$(PKG_BUILD_DIR)"/.prepared* "$(PKG_BUILD_DIR)"/.quilt_* "$(PKG_BUILD_DIR)"/.dep_files "$(PKG_BUILD_DIR)"/version.date; do \
				[ -e "$$$$f" ] && cp -a "$$$$f" "$$$$stmp/"; \
			done; \
			$(NATIVE_PKG_RUN) --script 'make distclean >/dev/null 2>&1 || make clean >/dev/null 2>&1 || true'; \
			for f in "$$$$stmp"/.prepared* "$$$$stmp"/.quilt_* "$$$$stmp"/.dep_files "$$$$stmp"/version.date; do \
				[ -e "$$$$f" ] && [ ! -e "$(PKG_BUILD_DIR)/$$$$(basename "$$$$f")" ] && cp -a "$$$$f" "$(PKG_BUILD_DIR)/"; \
			done; \
			rm -rf "$$$$stmp"; \
		fi; \
	fi
endef
define Native/MarkConfiguredOnce
	mkdir -p "$(NATIVE_PKG_STATE_DIR)" && touch "$(NATIVE_PKG_STATE_DIR)/configured.seen"
endef
# A build-tree rdep can run Compile without Configure. Recreate the private
# launcher environment for this ticket without importing any previous tree.
define Native/ResumeNinja
	$(if $(and $(native_ninja_tool),$(native_ninja_launcher)),\
		if [ ! -f "$(NATIVE_OVERLAY_TICKET)/ninja.json" ]; then $(native_ninja_begin) --resume; fi)
endef
# Expand inside the recipe, so a no-op or packaging-only invocation never
# assembles an overlay. Package submakes serialize these phases.
define Native/RefreshOverlayForBuild
	$$(if $$(and $$(NATIVE_DAILY_USERSPACE),$$(native_overlay_required)),$$(if $$(native_overlay_started),,$$(eval native_overlay_started := 1)$$(Native/InstallOverlay)))
endef
# LuCI minification and translation run during split-package installation.
# Inspect the same payload expansion as the pack key, defer installation until
# an actual recipe runs, and share the build-phase guard across split packages.
native_uses_root = $(strip $(foreach token,NATIVE_PKG_RUN native-pkg.py native-run.py \
	NATIVE_M2_DIR NATIVE_ROOT_DIR $(NATIVE_M2_DIR) $(NATIVE_ROOT_DIR),$(findstring $(token),$(1))))
define Native/RefreshOverlayForPack
$(if $(and $(NATIVE_DAILY_USERSPACE),$(call native_uses_root,\
	$(call Package/$(1)/install,/payload) $(call Package/$(1)/install_lib,/payload) $(call Package/$(1)/install-overlay,/payload))),\
	$(eval native_pack_input/$(1) := 1)$(Native/RefreshOverlayForBuild))
endef
Hooks/Configure/Pre += Native/CleanBeforeReconfigure
Hooks/Configure/Post += Native/MarkConfiguredOnce
Hooks/Compile/Pre += Native/ResumeNinja

NATIVE_GLOBAL_FLAG_CONFIG_VARS := \
	CONFIG_TARGET_OPTIMIZATION \
	CONFIG_PKG_CHECK_FORMAT_SECURITY \
	CONFIG_PKG_ASLR_PIE_ALL \
	CONFIG_PKG_ASLR_PIE_REGULAR \
	CONFIG_PKG_CC_STACKPROTECTOR_ALL \
	CONFIG_PKG_CC_STACKPROTECTOR_STRONG \
	CONFIG_PKG_CC_STACKPROTECTOR_REGULAR \
	CONFIG_PKG_FORTIFY_SOURCE_3 \
	CONFIG_PKG_FORTIFY_SOURCE_2 \
	CONFIG_PKG_FORTIFY_SOURCE_1 \
	CONFIG_PKG_RELRO_FULL \
	CONFIG_PKG_RELRO_PARTIAL \
	CONFIG_PKG_DT_RELR

ifneq ($(NATIVE_INPUT_OUTPUT),)
# Hash the userspace runner and root implementation, independent of kernel and image code.
native_root_sources = $(sort $(wildcard $(addprefix $(SCRIPT_DIR)/native_build/,__init__.py apk.py compat.py filesystem.py hashing.py paths.py) \
	$(SCRIPT_DIR)/native_build/runner/*.py $(SCRIPT_DIR)/native_build/root/*.py $(SCRIPT_DIR)/native_build/root/*/*.py))
.PHONY: native-build-inputs
native_input_vars := PKG_NAME PKG_VERSION PKG_RELEASE PKG_SOURCE PKG_SOURCE_URL \
	PKG_SOURCE_PROTO PKG_SOURCE_SUBDIR PKG_SOURCE_VERSION PKG_HASH PKG_MIRROR_HASH \
	PATCH_DIR NATIVE_INPUT_FILES NATIVE_RESOLVED_DEV_DEPENDS NATIVE_RESOLVED_TOOL_DEPENDS NATIVE_FLAGS_PROFILE NATIVE_CONFIGURE_ARGS \
	NATIVE_MAKE_FLAGS CONFIGURE_ARGS NATIVE_EXTRA_CFLAGS NATIVE_EXTRA_LDFLAGS \
	$(sort $(NATIVE_GLOBAL_FLAG_CONFIG_VARS) $(PKG_CONFIG_DEPENDS))
native-build-inputs:
	$(file >$(NATIVE_INPUT_OUTPUT),OpenWrt native Make inputs)
	$(if $(and $(NATIVE_GCC_CONFIG_OUTPUT),$(filter gcc,$(PKG_NAME))),$(file >$(NATIVE_GCC_CONFIG_OUTPUT),$(filter --%,$(Build/Configure))))
	$(foreach v,$(native_input_vars),$(file >>$(NATIVE_INPUT_OUTPUT),$(v)=$($(v))))
	$(foreach v,Build/Prepare Build/Configure Build/Compile Build/Install Download/gmp Download/mpfr Download/mpc,$(file >>$(NATIVE_INPUT_OUTPUT),$(v)=$(value $(v))))
	$(if $(and $(native_daily_inputs),$(filter 1,$(NATIVE_EXPLAIN_INPUTS) $(if $(NATIVE_APK_REUSE_INPUTS),,$(NATIVE_EXPLAIN_REBUILD)))),\
		$(file >>$(NATIVE_INPUT_OUTPUT),NINJA_BUILD_DIR=$(native_ninja_subdir))\
		$(file >>$(NATIVE_INPUT_OUTPUT),NINJA_LAST_RESULT=$(file <$(NATIVE_PKG_STATE_DIR)/ninja-last.json)))
	$(if $(and $(native_daily_inputs),$(filter 1,$(NATIVE_EXPLAIN_INPUTS))),\
		$(file >>$(NATIVE_INPUT_OUTPUT),COMPILER_INPUT=$(NATIVE_COMPILER_STAMP))\
		$(file >>$(NATIVE_INPUT_OUTPUT),COMPILER_REASONS=$(foreach p,$(sort $(IPKGS)),$(p)=$(native_compiler_reason/$(p))))\
		$(file >>$(NATIVE_INPUT_OUTPUT),COMPILER_DEPENDS=$(sort $(foreach p,$(IPKGS),$(native_compiler_input/$(p)))))\
		$(file >>$(NATIVE_INPUT_OUTPUT),DEVELOPMENT_INPUTS=$(strip $(NATIVE_DEV_INPUTS)))\
		$(file >>$(NATIVE_INPUT_OUTPUT),CHANGED_TOOLS=$(NATIVE_CHANGED_TOOLS))\
		$(file >>$(NATIVE_INPUT_OUTPUT),TOOL_REPACK=$(NATIVE_TOOL_REPACK))\
		$(file >>$(NATIVE_INPUT_OUTPUT),INPUT_STAMP=$(native_input_stamp))\
		$(file >>$(NATIVE_INPUT_OUTPUT),CONFIGURED_STAMP=$(STAMP_CONFIGURED)))
	$(if $(filter 1,$(NATIVE_APK_REUSE_INPUTS)),\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_MAKEFILES=$(filter-out $(DOTCONFIG) $(NATIVE_CONFIG) $(NATIVE_WORK_DIR)/%,$(sort $(MAKEFILE_LIST))) $(SCRIPT_DIR)/native-pkg.py $(SCRIPT_DIR)/native_flags.py $(SCRIPT_DIR)/native-root.py $(native_root_sources) $(SCRIPT_DIR)/merge-usr.py $(SCRIPT_DIR)/elf-abi.py $(SCRIPT_DIR)/rstrip.sh)\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_FLAGS=$(NATIVE_FLAGS_KEY_VALUE))\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_PREPARED_STAMP=$(STAMP_PREPARED))\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_SOURCE_DATE_EPOCH=$(PKG_SOURCE_DATE_EPOCH))\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_ROOT_MANIFEST=$(NATIVE_ROOT_MANIFEST))\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_HOST_MANIFEST=$(NATIVE_HOST_ROOT)/native-host-manifest.json)\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_OVERLAY_SOURCES=$(NATIVE_OVERLAY_DIR)/tool-sources.json)\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_REPO_DIR=$(NATIVE_REPO_DIR))\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_REPO_LOCK=$(NATIVE_REPO_LOCK))\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_PUBLIC_KEY=$(BUILD_KEY_APK_PUB))\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_STAGING_ROOT=$(STAGING_DIR_ROOT))\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_INSTALL_STAMP=$(PKG_INSTALL_STAMP))\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_IMAGE_PACKAGES=$(foreach p,$(sort $(NATIVE_PUBLISH_PKGS)),$(if $(filter y,$(CONFIG_PACKAGE_$(p))),$(p))))\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_APKS=$(foreach p,$(sort $(NATIVE_PUBLISH_PKGS)),$(p):$(PACK_$(p))))\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_BUILT_STAMP=$(STAMP_BUILT))\
		$(file >>$(NATIVE_INPUT_OUTPUT),REUSE_RECEIPT=$(NATIVE_PKG_STATE_DIR)/signed-build.json))
	@:
endif

Native/InstallOverlay = $(call Native/OverlayInstallCommand)
ifeq ($(NATIVE_ALLOW_M2_EXPERIMENTAL),1)
NATIVE_M2_EXPERIMENTAL_PACKAGE := $(filter $(BUILD_SUBDIR),$(addprefix package/,$(NATIVE_M2_EXPERIMENTAL_RECIPES)))
endif

define Native/OverlayInstallCommand
	python3 "$(SCRIPT_DIR)/native-root.py" overlay-install \
		--repo "$(TOPDIR)" \
		$(if $(NATIVE_BOOTSTRAP_STAGE),--root-stage "$(NATIVE_BOOTSTRAP_STAGE)" \
			--seed-dir "$(NATIVE_BOOTSTRAP_SEED)" --package-dir "$(NATIVE_REPO_DIR)" \
			--m2-repo-dir "$(or $(NATIVE_BOOTSTRAP_APK_DIR),$(NATIVE_M2_DIR)/repo)" \
			$(if $(and $(NATIVE_BOOTSTRAP_TOOL_REPO),$(filter $(BUILD_SUBDIR),$(NATIVE_BOOTSTRAP_TOOL_TARGETS))),--extra-repo-dir "$(NATIVE_BOOTSTRAP_TOOL_REPO)"),\
		--root-dir "$(NATIVE_ROOT_DIR)" \
		--root-manifest "$(NATIVE_ROOT_MANIFEST)" \
		--repo-dir "$(NATIVE_REPO_DIR)") \
		--state-dir "$(NATIVE_PKG_STATE_DIR)" \
		--pkg-info-dir "$(PKG_INFO_DIR)" \
		$(if $(NATIVE_DAILY_USERSPACE),--build-only) \
		$(if $(native_ninja_incremental),--ninja-inputs) $(if $(native_ninja_tool),--cpp-cache) \
		$(if $(NATIVE_OVERLAY_TOOL_INPUTS),--tool-inputs "$(NATIVE_OVERLAY_TOOL_INPUTS)") \
		--lock-file "$(NATIVE_REPO_LOCK)" \
		--dev-depends '$(NATIVE_RESOLVED_DEV_DEPENDS)' \
		--tool-depends '$(NATIVE_RESOLVED_TOOL_DEPENDS)' $(1)
endef

# A new flags.stamp would force CleanBeforeReconfigure to delete a valid
# build tree. Carry only the timestamp of identical legacy flags from a
# completed configure/build. Never adopt another recipe's registered state,
# overlay or publish stamp. Make still checks source, ABI and compiler inputs.
define Native/MigrateFlags
	old="$(NATIVE_LEGACY_STATE_DIR)"; \
	if [ ! -e "$$@" ] && [ ! -e "$$(@D)/configured.seen" ] && \
	   [ ! -e "$$$$old/objects.json" ] && [ -f "$$$$old/flags.stamp" ] && [ -f "$(PKG_INSTALL_STAMP)" ] && \
	   [ -f "$(STAMP_PREPARED)" ] && [ -f "$(STAMP_CONFIGURED)" ] && [ -f "$(STAMP_BUILT)" ] && \
	   [ -f "$$$$old/configured.seen" ] && [ -f "$$$$old/published.stamp" ] && \
	   [ ! "$(STAMP_PREPARED)" -nt "$$$$old/configured.seen" ] && \
	   [ ! "$$$$old/flags.stamp" -nt "$$$$old/configured.seen" ] && \
	   [ ! "$$$$old/configured.seen" -nt "$(STAMP_CONFIGURED)" ] && \
	   [ ! "$(STAMP_CONFIGURED)" -nt "$(STAMP_BUILT)" ] && \
	   [ ! "$(STAMP_BUILT)" -nt "$$$$old/published.stamp" ] && \
	   cmp -s "$$$$tmp" "$$$$old/flags.stamp"; then \
		touch -r "$$$$old/flags.stamp" "$$$$tmp" && \
		echo "Reusing native flags: $(PKG_NAME) -> $(NATIVE_STATE_NAME)"; \
	fi;
endef

# Keep the Make edge for ordering and -W. A missing record or a changed hash
# must invalidate the consumer even if a restored file has an old timestamp.
native_dev_input = $(if $(2),$(PKG_INFO_DIR)/$(1).dev-hash \
	$(if $(filter DEV:$(1)=$(2),$(native_dev_record)),,FORCE),FORCE)

# A variant shares one configure step. BuildTarget/ipkg appends to IPKGS
# only for selected outputs of this variant, after resolving PKGARCH.
define Native/CompilerDependency
  ifneq ($$(filter $(1),$$(IPKGS)),)
    native_compiler_reason/$(1) := $(if $(filter all,$(PKGARCH)),noarch,$$(call native_compiler_reason,$(1),$(PKG_BUILD_DIR)/.pkgdir/$(1)))
    native_compiler_input/$(1) := $$(call native_compiler_input,$$(native_compiler_reason/$(1)))
    $$(native_input_stamp): $$(native_compiler_input/$(1))

    ifneq ($$(native_daily_inputs),)
      # The build overlay is assembled after Make decides to build. Use the
      # selected development payloads, even for packages without a SONAME.
      ifndef native_inputs_checked
        native_inputs_checked := 1
        native_dev_record := $$(if $$(strip $$(NATIVE_RESOLVED_DEV_DEPENDS) $$(NATIVE_RESOLVED_TOOL_DEPENDS)),\
		$$(filter DEV:%,$$(file <$(NATIVE_OVERLAY_DIR)/.digest)))
        native_overlay_dev := $$(foreach entry,$$(patsubst DEV:%,%,$$(native_dev_record)),\
		$$(firstword $$(subst =, ,$$(entry))))
        NATIVE_DEV_INPUTS := $$(sort $$(foreach dep,$$(sort $$(NATIVE_RESOLVED_DEV_DEPENDS) $$(native_overlay_dev)),\
		$$(call native_dev_input,$$(dep),$$(strip $$(file <$(PKG_INFO_DIR)/$$(dep).dev-hash)))))
        $$(native_input_stamp): $$(NATIVE_DEV_INPUTS)
        ifneq ($$(and $$(strip $$(NATIVE_RESOLVED_TOOL_DEPENDS)),$$(wildcard $$(STAMP_BUILT))),)
          # A newer compiler already forces this stage to load fresh tools.
          # Still report every changed input in the diagnostic view.
          NATIVE_CHANGED_TOOLS := $$(shell \
		$$(if $$(NATIVE_EXPLAIN_INPUTS),,$$(if $$(native_compiler_input/$(1)),test "$$(native_compiler_input/$(1))" -nt "$$(native_input_stamp)" ||)) \
		python3 -B "$(SCRIPT_DIR)/native_overlay.py" --changed-tools \
		"$(NATIVE_OVERLAY_DIR)" "$(NATIVE_ROOT_MANIFEST)" "$(NATIVE_REPO_DIR)" $$(NATIVE_RESOLVED_TOOL_DEPENDS) || echo unknown)
        endif
      endif
      ifneq ($$(strip $$(NATIVE_CHANGED_TOOLS)),)
        # An install-time generator with no build steps only invalidates
        # the staged payload and the signed package.
        ifneq ($$(call native_pack_only,$(1)),)
          NATIVE_TOOL_REPACK += $(1)
          $$(PACK_TARGET_$(1)) $(PKG_BUILD_DIR)/.pkgdir/$(1).installed: FORCE
        else
          $$(native_input_stamp): FORCE
        endif
      endif
    endif
  endif
endef

define Native/CoreTargets
  NATIVE_FLAGS_KEY_VALUE = profile=$$(NATIVE_FLAGS_PROFILE)|cflags=$$(NATIVE_EFFECTIVE_CFLAGS)|cxxflags=$$(NATIVE_EFFECTIVE_CXXFLAGS)|cppflags=$$(NATIVE_EFFECTIVE_CPPFLAGS)|ldflags=$$(NATIVE_EFFECTIVE_LDFLAGS)|configure=$$(NATIVE_CONFIGURE_ARGS)|make=$$(NATIVE_MAKE_FLAGS)|subdirs=$$(PKG_SUBDIRS)|gcfg=$$(foreach v,$$(NATIVE_GLOBAL_FLAG_CONFIG_VARS),$$(v)=$$($$(v)))|cfg=$$(foreach v,$$(sort $$(PKG_CONFIG_DEPENDS) $$(NATIVE_DEPENDENCY_CONFIG_VARS)),$$(v)=$$($$(v)))$$(if $$(NATIVE_EXTRA_ENV),|env=$$(NATIVE_EXTRA_ENV))$$(if $$(NATIVE_EXTRA_ENV_ARGS),|env_args=$$(NATIVE_EXTRA_ENV_ARGS))$$(if $$(NATIVE_MAKE_INSTALL_FLAGS),|install=$$(NATIVE_MAKE_INSTALL_FLAGS))$$(if $$(CMAKE_OPTIONS),|cmake=$$(CMAKE_OPTIONS))$$(if $$(MESON_ARGS),|meson=$$(MESON_ARGS))$$(if $$(MESON_VARS),|meson_vars=$$(MESON_VARS))$$(if $$(PYTHON3_PKG_BUILD_ARGS),|py3=$$(PYTHON3_PKG_BUILD_ARGS))$$(if $$(NATIVE_CARGO_FLAGS_KEY),|cargo=$$(NATIVE_CARGO_FLAGS_KEY))

  $(NATIVE_FLAGS_STAMP) : export NATIVE_FLAGS_KEY=$$(NATIVE_FLAGS_KEY_VALUE)
  $(NATIVE_FLAGS_STAMP): FORCE
	@mkdir -p $$(@D)
	$$(if $$(NATIVE_OVERLAY_TICKET),@printf '%s\n' "$(PKG_NAME)" "$(PKG_VERSION)" "$(NATIVE_PKG_STATE_DIR)" "$(PKG_BUILD_DIR)" "$(NATIVE_BUILD_DIR)" "$(PKG_INSTALL_STAMP)" "$(PKG_SKIP_DOWNLOAD)$(QUILT)" "$$(NATIVE_PUBLISH_PKGS)" > "$$(NATIVE_OVERLAY_TICKET)/objects")
	@tmp=$$$$(mktemp "$$@.XXXXXX"); \
	printf '%s\n' "$$$$NATIVE_FLAGS_KEY" > "$$$$tmp"; \
	$(if $(and $(NATIVE_LEGACY_STATE_DIR),$(if $(wildcard $(NATIVE_FLAGS_STAMP)),,1)),$(Native/MigrateFlags)) \
	if [ ! -f "$$@" ] || ! cmp -s "$$$$tmp" "$$@"; then \
		mv "$$$$tmp" "$$@"; \
	else \
		rm -f "$$$$tmp"; \
	fi

  $$(STAMP_CONFIGURED): $(NATIVE_FLAGS_STAMP)

  ifeq ($(NATIVE_DAILY_USERSPACE),1)
    # Cached CMake rules refer to sccache and Meson tracks a native file.
    # Drop both when explicitly returning to an uncached build.
    ifneq ($(native_ninja_launcher),)
      ifeq ($(native_ninja_tool),)
        $$(STAMP_CONFIGURED): FORCE
      endif
    endif
    # A retry after a failed compile/install must configure against the
    # newly selected overlay before reusing any upstream build state.
    ifeq ($(wildcard $(STAMP_BUILT)),)
      ifneq ($(filter compile .compile install .install,$(MAKECMDGOALS)),)
        $$(STAMP_CONFIGURED): FORCE
      endif
    endif
    # package.mk checks the development and runtime ABI closures together
    # against each selected output's actual ELF imports.
    ifeq ($(CONFIG_USE_APK),)
      $$(STAMP_PREPARED): $$(call library_abi_stamps,$$(call _dep_closure,$$(NATIVE_RESOLVED_DEV_DEPENDS),))
    endif
  else ifeq ($(NATIVE_BOOTSTRAP_STAGE),m1-host-tools)
    # The M1 orchestrator supplies the resolved signed closure through NATIVE_BOOTSTRAP_UPPER.
  else ifneq ($(strip $(NATIVE_RESOLVED_DEV_DEPENDS) $(NATIVE_RESOLVED_TOOL_DEPENDS)),)
    -include $(NATIVE_OVERLAY_DEPS_FILE)

    $(NATIVE_OVERLAY_SPEC_STAMP): FORCE
	@mkdir -p $$(@D)
	@tmp=$$$$(mktemp "$$@.XXXXXX"); \
	root_gen=$$$$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("generation_id",""))' "$(NATIVE_ROOT_MANIFEST)" 2>/dev/null || true); \
	printf '%s\n' "$$$$root_gen" '$(NATIVE_REPO_DIR)' '$(sort $(NATIVE_RESOLVED_DEV_DEPENDS) $(NATIVE_RESOLVED_TOOL_DEPENDS))' > "$$$$tmp"; \
	if [ ! -f "$$@" ] || ! cmp -s "$$$$tmp" "$$@"; then \
		mv "$$$$tmp" "$$@"; \
	else \
		rm -f "$$$$tmp"; \
	fi

    $(NATIVE_OVERLAY_SYNCED): $(NATIVE_OVERLAY_SPEC_STAMP) $(foreach d,$(NATIVE_RESOLVED_DEV_DEPENDS),$(PKG_INFO_DIR)/$(d).dev-hash)
	$(Native/InstallOverlay)
	@touch "$$@"

    $(NATIVE_OVERLAY_INSTALLED): $(NATIVE_OVERLAY_SYNCED)
	@:

    $$(STAMP_CONFIGURED): $(NATIVE_OVERLAY_INSTALLED)
  endif

  $(NATIVE_PUBLISH_STAMP): $(if $(filter 1,$(NATIVE_AUTO_INDEX)),$(if $(shell test -s "$(PACKAGE_DIR)/packages.adb" && echo y),,FORCE))
	@mkdir -p "$$(@D)"
	python3 "$(SCRIPT_DIR)/native-root.py" publish-apks \
		--repo "$(TOPDIR)" \
		--package-dir "$(PACKAGE_DIR)" \
		--lock-file "$(NATIVE_REPO_LOCK)" \
		$(if $(NATIVE_DAILY_USERSPACE),--abi-pkg-info-dir "$(PKG_INFO_DIR)" $$(foreach p,$$(NATIVE_PUBLISH_PKGS),--abi-payload "$$(p):$$(IDIR_$$(p))")) \
		$(if $(NATIVE_M2_EXPERIMENTAL_PACKAGE),--track m2 --source m2,--track userspace --source "$(BUILD_SUBDIR)$(if $(BUILD_VARIANT),:$(BUILD_VARIANT))") \
		$$(foreach p,$$(NATIVE_PUBLISH_PKGS),--apk "$$(p):$$(STAGE_PACK_$$(p)):$$(PACK_$$(p))") \
		$$(foreach p,$$(call native_dev_packages,$$(NATIVE_PUBLISH_PKGS)),--dev-hash "$$(IDIR_$$(p)):$(PKG_INFO_DIR)/$$(p).dev-hash") \
		$(if $(filter 1,$(NATIVE_AUTO_INDEX)),--auto-index --sign-key "$(BUILD_KEY_APK_SEC)" --pub-key "$(BUILD_KEY_APK_PUB)")
	@for f in $$(foreach p,$$(NATIVE_PUBLISH_PKGS),"$$(PACK_$$(p))"); do [ -s "$$$$f" ] || exit 1; done
	@touch "$$@"
endef

define Build/Configure/Default
	$(NATIVE_PKG_RUN) --script 'if [ -x ./configure ]; then ./configure $(NATIVE_CONFIGURE_ARGS) $(1); fi'
endef

NATIVE_MAKE_JOB_ARG = $(if $(filter --jobserver-auth=fifo:%,$(MAKE_JOBSERVER)),,-j$(NATIVE_PKG_JOBS))
NATIVE_NINJA_JOB_ARG = $(if $(filter --jobserver-auth=fifo:%,$(MAKE_JOBSERVER)),,-j$(NATIVE_PKG_JOBS))

define Build/Compile/Default
	+$(NATIVE_PKG_RUN) $(if $(MAKE_JOBSERVER),--jobserver-auth="$(MAKE_JOBSERVER)") -- /usr/bin/make $(NATIVE_MAKE_JOB_ARG) $(NATIVE_MAKE_FLAGS) $(1)
endef

define Build/Install/Default
	$(NATIVE_PKG_RUN) -- /usr/bin/make DESTDIR=/work/destdir $(NATIVE_MAKE_INSTALL_FLAGS) $(if $(1),$(1),install)
endef

Build/Configure=$(call Build/Configure/Default,)
Build/Compile=$(call Build/Compile/Default,$(if $(PKG_SUBDIRS),SUBDIRS='$(PKG_SUBDIRS)'))
Build/Install=$(if $(PKG_INSTALL),$(call Build/Install/Default,))

# Compare the unexpanded adapters. Expanding an arbitrary recipe to decide
# whether to run it can execute shell commands or modify Make state.
native_daily_inputs = $(and $(NATIVE_DAILY_USERSPACE),$(CONFIG_USE_APK),\
	$(if $(NATIVE_KERNEL_TOOLS)$(NATIVE_KERNEL_PHASE)$(DUMP)$(QUILT)$(PKG_INPUTS_ONLY),,1))
ifneq ($(native_daily_inputs),)
  # Keep the recipe's normal find selection, but key preparation on logical
  # names and contents. The build tree still has its separate rdep check.
  PKG_PREPARE_CONTENT_HASH := 1
  PKG_PREPARED_DEPENDS += $(if $(NATIVE_RESOLVED_DEV_DEPENDS),native_dev_graph)
  # Shared build adapters can change the invoked command without changing
  # recipe flags. Only fingerprint adapters included by this producer.
  native_adapter_inputs = $(filter-out $(CURDIR)/%,$(filter $(TOPDIR)/feeds/%.mk $(TOPDIR)/package/feeds/%.mk \
	$(addprefix $(INCLUDE_DIR)/,cmake.mk meson.mk rust-%.mk bpf.mk nls.mk \
	gnome-%.mk kf6-package.mk gobject-introspection.mk openssl-module.mk \
	$(if $(filter autoreconf gettext-version libtool,$(PKG_FIXUP)),autotools.mk)),\
	$(abspath $(MAKEFILE_LIST))))
  native_recipe_hash = set -o pipefail; digest=$$(find "$(CURDIR)" $(sort $(native_adapter_inputs) $(abspath $(wildcard $(PKG_FILE_DEPENDS)))) \
	$(patsubst -x,-not -path,$(DEP_FINDPARAMS)) \
	$(foreach path,$(PKG_PREPARE_EXCLUDE),-not -path "$(path)" -not -path "$(patsubst %/*,%,$(path))") \
	-print0 | python3 -B "$(SCRIPT_DIR)/native_build/hashing.py" "$(TOPDIR)" "$(NATIVE_WORK_DIR)") && printf '%s' "$$digest"
  PKG_FILES_MD5 = $(eval PKG_FILES_MD5:=$(or $(shell $(native_recipe_hash)),$(error Cannot hash inputs for $(PKG_NAME))))$(PKG_FILES_MD5)
endif
native_builtin/Build/Prepare := $(value Build/Prepare)
native_builtin/Build/Prepare/Default := $(value Build/Prepare/Default)
native_builtin/Build/Configure := $(value Build/Configure)
native_builtin/Build/Configure/Default := $(value Build/Configure/Default)
native_builtin/Build/Install := $(value Build/Install)
native_custom_step = $(if $(strip $(value $(1))),$(if $(and \
	$(findstring $(native_builtin/$(1)),$(value $(1))),\
	$(findstring $(value $(1)),$(native_builtin/$(1)))),,1))

# Invalidate the first stage that can use these inputs. Preparation normally
# only unpacks the sources, but hooks and sandbox commands can generate files.
native_prepare_inputs = $(strip $(foreach step,Build/Prepare Build/Prepare/Default PKG_UNPACK UNPACK_CMD \
	$(Hooks/Prepare/Pre) $(Hooks/Prepare/Post),\
		$(call native_uses_root,$(value $(step)))))
native_input_stamp = $(if $(and $(native_daily_inputs),$(native_prepare_inputs)),$(STAMP_PREPARED),$(STAMP_CONFIGURED))

native_build_step = $(or \
	$(if $(native_prepare_inputs),prepare),\
	$(if $(strip $(value Build/Compile)),compile),\
	$(if $(strip $(PKG_INSTALL) $(call native_custom_step,Build/Install) $(value Build/InstallDev)),install),\
	$(if $(strip $(Hooks/Prepare/Pre) $(Hooks/Prepare/Post) \
		$(filter-out Native/CleanBeforeReconfigure,$(Hooks/Configure/Pre)) \
		$(filter-out Native/MarkConfiguredOnce,$(Hooks/Configure/Post)) \
		$(filter-out Native/ResumeNinja,$(Hooks/Compile/Pre)) $(Hooks/Compile/Post) $(Hooks/Install/Post)),hook),\
	$(if $(or $(call native_custom_step,Build/Configure),$(call native_custom_step,Build/Configure/Default),\
		$(wildcard $(PKG_BUILD_DIR)/configure $(PKG_BUILD_DIR)/Makefile)),configure))
native_pack_only = $(if $(native_build_step),,$(native_pack_input/$(1)))
native_compiler_input = $(if $(filter prebuilt,$(1)),$(PKG_INFO_DIR)/.m2.sonames,$(if \
	$(filter-out noarch payload,$(1)),$(NATIVE_COMPILER_STAMP)))

# Check each selected output separately. The sibling contract is written
# even for packages with no ELF files, unlike the installed ELF inventory.
native_elf_state_complete = $(and $(wildcard $(STAMP_BUILT)),$(wildcard $(NATIVE_PUBLISH_STAMP)),\
	$(wildcard $(1).installed),$(wildcard $(1).sibling-abi),\
	$(wildcard $(1).elf.depends),$(wildcard $(1).elf.provides))
native_elf_records = $(strip $(file <$(1).elf.depends) $(file <$(1).elf.provides) \
	$(wildcard $(1)/usr/lib/apk/packages/*.elf.json))
native_no_elf_payload = $(and $(native_daily_inputs),$(call native_elf_state_complete,$(1)),\
	$(if $(call native_elf_records,$(1)),,1),\
	$(findstring "files":{},$(file <$(1).sibling-abi)),\
	$(findstring "depends":[],$(file <$(1).sibling-abi)))

# A plain payload with no build steps cannot depend on the compiler. The
# default configure command only runs a script when one exists in the source.
# A hash-pinned archive with no configure or build command can also contain
# upstream ELF files. Keep the M2 ABI input and package.mk's import checks.
# Keep the full dependency for probes, generators, hooks and unknown state.
native_compiler_reason = $(or \
	$(if $(native_daily_inputs),,standard),\
	$(native_build_step),\
	$(if $(or $(call native_custom_step,Build/Prepare),$(call native_custom_step,Build/Prepare/Default)),prepare),\
	$(if $(strip $(NATIVE_RESOLVED_DEV_DEPENDS) $(NATIVE_RESOLVED_TOOL_DEPENDS)),dependencies),\
	$(if $(native_pack_input/$(1)),pack),\
	$(if $(call native_elf_state_complete,$(2)),,incomplete),\
	$(if $(call native_elf_records,$(2)),$(if $(and \
			$(PKG_SOURCE),$(filter-out skip,$(PKG_HASH)),\
			$(if $(strip $(value Build/Configure)),,1),\
			$(strip $(file <$(2)/usr/lib/apk/packages/$(1).elf.json)),\
			$(strip $(file <$(PKG_INFO_DIR)/.m2.sonames))),prebuilt,elf)),payload)

.PHONY: native-pkg-clean
native-pkg-clean:
	rm -rf "$(NATIVE_PKG_STATE_DIR)"
	$(if $(filter-out $(PKG_BUILD_DIR),$(NATIVE_BUILD_DIR)),rm -rf "$(NATIVE_BUILD_DIR)")
	rm -f "$(PKG_INSTALL_STAMP)" "$(PKG_INSTALL_STAMP).flags"
	$(foreach p,$(BUILD_PACKAGES),rm -f "$(STAGING_DIR_ROOT)/stamp/.$(p)_installed" "$(PKG_INFO_DIR)/$(p).provides" "$(PKG_INFO_DIR)/$(p).dev-hash" $(if $(NATIVE_DAILY_USERSPACE),,"$(PKG_INFO_DIR)/$(p).sonames" "$(PKG_INFO_DIR)/$(p).private" "$(PKG_INFO_DIR)/$(p).version" "$(PKG_INFO_DIR)/$(p).version.aliases");)
	$(if $(strip $(BUILD_PACKAGES)),python3 "$(SCRIPT_DIR)/native-root.py" remove-apks \
		--repo "$(TOPDIR)" \
		--package-dir "$(PACKAGE_DIR)" \
		--lock-file "$(NATIVE_REPO_LOCK)" \
		$(if $(NATIVE_M2_EXPERIMENTAL_PACKAGE),--track m2 --source m2,--track userspace --source "$(BUILD_SUBDIR)$(if $(BUILD_VARIANT),:$(BUILD_VARIANT))") \
		--pkgs '$(BUILD_PACKAGES)' \
		$(if $(filter 1,$(NATIVE_AUTO_INDEX)),--auto-index --sign-key "$(BUILD_KEY_APK_SEC)" --pub-key "$(BUILD_KEY_APK_PUB)"))

clean: native-pkg-clean

endif # __native_package_pre

endif # NATIVE_BUILD=1
