# SPDX-License-Identifier: GPL-2.0-only
#
# Copyright (C) 2007 OpenWrt.org

TOPDIR:=${CURDIR}
LC_ALL:=C
LANG:=C
TZ:=UTC
export TOPDIR LC_ALL LANG TZ

empty:=
space:= $(empty) $(empty)
$(if $(findstring $(space),$(TOPDIR)),$(error ERROR: The path to the OpenWrt directory must not include any spaces))

world:

ifeq ($(NATIVE_KERNEL_TRACK),1)
  export NATIVE_KERNEL_TRACK
  ifeq ($(NATIVE_BUILD),1)
    $(error NATIVE_BUILD=1 cannot be combined with NATIVE_KERNEL_TRACK=1)
  endif
endif

DISTRO_PKG_CONFIG:=$(shell $(TOPDIR)/scripts/command_all.sh pkg-config | grep -e '/usr' -e '/nix/store' -m 1)
export DISTRO_PKG_CONFIG

export ORIG_PATH:=$(if $(ORIG_PATH),$(ORIG_PATH),$(PATH))
ifeq ($(NATIVE_KERNEL_TRACK),1)
  export PATH:=$(if $(STAGING_DIR),$(abspath $(STAGING_DIR)/../host/bin),$(TOPDIR)/staging_dir/host/bin):$(PATH)
else
  include $(TOPDIR)/include/native-layout.mk
  export PATH:=$(or $(NATIVE_HOST_ROOT),$(TOPDIR)/build_dir/native-host)/staging_dir/host/bin:$(PATH)
endif

ifneq ($(OPENWRT_BUILD),1)
  _SINGLE=export MAKEFLAGS=$(space);

  override OPENWRT_BUILD=1
  export OPENWRT_BUILD
  GREP_OPTIONS=
  export GREP_OPTIONS
  CDPATH=
  export CDPATH
  include $(TOPDIR)/include/debug.mk
  include $(TOPDIR)/include/depends.mk
  include $(TOPDIR)/include/toplevel.mk
else ifeq ($(NATIVE_KERNEL_TRACK),1)
  include rules.mk
  include $(INCLUDE_DIR)/depends.mk
  include $(INCLUDE_DIR)/subdir.mk
  include target/Makefile
  include package/Makefile
  include tools/Makefile
  include toolchain/Makefile

# Include the test suite Makefile if it exists
-include tests/Makefile

$(toolchain/stamp-compile): $(tools/stamp-compile) $(if $(CONFIG_BUILDBOT),toolchain_rebuild_check)
$(target/stamp-compile): $(toolchain/stamp-compile) $(tools/stamp-compile) $(BUILD_DIR)/.prepared
$(package/stamp-compile): $(target/stamp-compile) $(package/stamp-cleanup)
$(package/stamp-install): $(package/stamp-compile)
$(target/stamp-install): $(package/stamp-compile) $(package/stamp-install)
check: $(tools/stamp-check) $(toolchain/stamp-check) $(package/stamp-check)

printdb:
	@true

prepare: $(target/stamp-compile)

_clean: FORCE
	rm -rf $(BUILD_DIR) $(STAGING_DIR) $(BIN_DIR) $(OUTPUT_DIR)/packages/$(ARCH_PACKAGES) $(TOPDIR)/staging_dir/packages

clean: _clean
	rm -rf $(BUILD_LOG_DIR)

targetclean: _clean
	rm -rf $(TOOLCHAIN_DIR) $(BUILD_DIR_BASE)/hostpkg $(BUILD_DIR_TOOLCHAIN)

dirclean: targetclean clean
	rm -rf $(STAGING_DIR_HOST) $(STAGING_DIR_HOSTPKG) $(BUILD_DIR_BASE)/host
	rm -rf $(TMP_DIR)
	$(MAKE) -C $(TOPDIR)/scripts/config clean

toolchain_rebuild_check:
	$(SCRIPT_DIR)/check-toolchain-clean.sh

cacheclean:
ifneq ($(CONFIG_CCACHE),)
	$(STAGING_DIR_HOST)/bin/ccache -C
endif

ifndef DUMP_TARGET_DB
$(BUILD_DIR)/.prepared: Makefile
	@mkdir -p $$(dirname $@)
	@touch $@

tmp/.prereq_packages: .config
	unset ERROR; \
	for package in $(sort $(prereq-y) $(prereq-m)); do \
		$(_SINGLE)$(NO_TRACE_MAKE) -s -r -C package/$$package prereq || ERROR=1; \
	done; \
	if [ -n "$$ERROR" ]; then \
		echo "Package prerequisite check failed."; \
		false; \
	fi
	touch $@
endif

# check prerequisites before starting to build
prereq: $(target/stamp-prereq) tmp/.prereq_packages
	@if [ ! -f "$(INCLUDE_DIR)/site/$(ARCH)" ]; then \
		echo 'ERROR: Missing site config for architecture "$(ARCH)" !'; \
		echo '       The missing file will cause configure scripts to fail during compilation.'; \
		echo '       Please provide a "$(INCLUDE_DIR)/site/$(ARCH)" file and restart the build.'; \
		exit 1; \
	fi

$(BIN_DIR)/profiles.json: FORCE
	$(if $(CONFIG_JSON_OVERVIEW_IMAGE_INFO), \
		mkdir -p $(BIN_DIR) $(TMP_DIR); \
		WORK_DIR=$(BUILD_DIR)/json_info_files \
			$(SCRIPT_DIR)/json_overview_image_info.py $(TMP_DIR)/.profiles.json && \
		$(call cp_if_changed,$(TMP_DIR)/.profiles.json,$@) \
	)

json_overview_image_info: $(BIN_DIR)/profiles.json

checksum: FORCE
	$(call sha256sums,$(BIN_DIR),$(CONFIG_BUILDBOT))

buildversion: FORCE
	mkdir -p $(BIN_DIR) $(TMP_DIR)
	$(SCRIPT_DIR)/getver.sh > $(TMP_DIR)/.version.buildinfo
	$(call cp_if_changed,$(TMP_DIR)/.version.buildinfo,$(BIN_DIR)/version.buildinfo)

feedsversion: FORCE
	mkdir -p $(BIN_DIR) $(TMP_DIR)
	$(SCRIPT_DIR)/feeds list -fs > $(TMP_DIR)/.feeds.buildinfo
	$(call cp_if_changed,$(TMP_DIR)/.feeds.buildinfo,$(BIN_DIR)/feeds.buildinfo)

# diffconfig.sh runs the config parser over the whole tree twice, which takes
# two seconds of every build. Skip it while neither .config nor a Kconfig file
# is newer than the file it wrote last time. include/toplevel.mk guards the
# sync check of .config the same way.
DIFFCONFIG_FILES:=.config Config.in config target toolchain package feeds \
	tmp/.config-package.in tmp/.config-target.in tmp/.config-feeds.in scripts/config/conf

diffconfig: FORCE
	mkdir -p $(BIN_DIR)
	@[ -f $(BIN_DIR)/config.buildinfo ] && \
		[ -z "$$(find $(DIFFCONFIG_FILES) -newer $(BIN_DIR)/config.buildinfo \
			\( -name .config -o -name conf -o -name '*.in' -o -name 'Config.*' \) \
			-print -quit 2>/dev/null)" ] || \
		$(SCRIPT_DIR)/diffconfig.sh > $(BIN_DIR)/config.buildinfo

buildinfo: FORCE
	$(_SINGLE)$(SUBMAKE) -r diffconfig buildversion feedsversion

prepare: .config $(tools/stamp-compile) $(toolchain/stamp-compile)
	$(_SINGLE)$(SUBMAKE) -r buildinfo

world: prepare $(target/stamp-compile) $(package/stamp-compile) $(package/stamp-install) $(target/stamp-install) FORCE
	$(_SINGLE)$(SUBMAKE) -r package/index json_overview_image_info checksum
ifneq ($(CONFIG_CCACHE),)
	$(STAGING_DIR_HOST)/bin/ccache -s
endif

ifneq ($(filter rolling-packages,$(MAKECMDGOALS)),)
  ifeq ($(ROLLING_APK_DIR),)
    $(error Use build-and-publish.py with --rolling)
  endif
  ifneq ($(strip $(IGNORE_ERRORS)$(NO_DEPS)$(QUILT)$(DEVELOPER)),)
    $(error Rolling builds require the complete package dependency graph)
  endif
  rolling-packages: prepare $(package/stamp-cleanup)
	+$(SUBMAKE) -r package/compile
	+$(SUBMAKE) -r package/kernel-bundle
  .PHONY: rolling-packages
endif

.PHONY: clean dirclean prereq prepare world package/symlinks package/symlinks-install package/symlinks-clean

else ifeq ($(NATIVE_KERNEL_PHASE),1)

ifneq ($(NATIVE_BUILD),1)
  $(error kernel phase requires the unified native backend)
endif
include rules.mk
include $(INCLUDE_DIR)/depends.mk
include $(INCLUDE_DIR)/subdir.mk
include target/Makefile
include package/Makefile
$(STAGING_DIR)/.prepared $(BIN_DIR):
	mkdir -p $(STAGING_DIR)/pkginfo $(STAGING_DIR)/stamp $(STAGING_DIR_IMAGE) $(BIN_DIR)
	touch $(STAGING_DIR)/.prepared

else ifeq ($(NATIVE_PREP_MODE),1)

include $(TOPDIR)/include/native-prep.mk

else

export NATIVE_BUILD := 1
export MAKE_JOBSERVER = $(filter --jobserver%,$(MAKEFLAGS))
export QUIET ?= 1

include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/depends.mk
include $(INCLUDE_DIR)/subdir.mk

curdir := package

-include $(TMP_DIR)/.packagedeps

# Frozen M2 toolchain baseline recipes (8 recipes).
# Satisfied by baseline by default; explicit experimental rebuilds require
# NATIVE_ALLOW_M2_EXPERIMENTAL=1 with a separate repo and work directory.
NATIVE_M2_SATISFIED_BUILDDIRS := \
	libs/toolchain \
	libs/glibc \
	libs/zlib \
	devel/binutils \
	feeds/packages/gcc \
	feeds/packages/make \
	feeds/packages/pkgconf

ifeq ($(NATIVE_ALLOW_M2_EXPERIMENTAL),1)
  ifeq ($(abspath $(PACKAGE_DIR)),$(abspath $(TOPDIR)/bin/systemd/packages/x86_64))
    $(error NATIVE_ALLOW_M2_EXPERIMENTAL=1 requires an isolated NATIVE_REPO_DIR outside bin/systemd/packages/x86_64)
  endif
  NATIVE_EXPLICIT_BUILDDIRS := $(patsubst package/%/compile,%,$(filter package/%/compile,$(MAKECMDGOALS)))
  export NATIVE_M2_EXPERIMENTAL_RECIPES := $(strip \
	$(foreach recipe,$(NATIVE_M2_SATISFIED_BUILDDIRS), \
		$(if $(filter $(recipe) $(notdir $(recipe)),$(NATIVE_EXPLICIT_BUILDDIRS)),$(recipe))))
  NATIVE_M2_EFFECTIVE_SATISFIED := $(filter-out $(NATIVE_M2_EXPERIMENTAL_RECIPES),$(NATIVE_M2_SATISFIED_BUILDDIRS))
else
  NATIVE_M2_EXPERIMENTAL_RECIPES :=
  NATIVE_M2_EFFECTIVE_SATISFIED := $(NATIVE_M2_SATISFIED_BUILDDIRS)
endif

NATIVE_SATISFIED_BUILDDIRS := $(sort $(NATIVE_M2_EFFECTIVE_SATISFIED) $(NATIVE_KERNEL_SATISFIED_BUILDDIRS) $(NATIVE_BOOTSTRAP_SATISFIED))

$(curdir)//compile :=
$(curdir)/builddirs := $(filter-out $(NATIVE_SATISFIED_BUILDDIRS),$(sort $(package-) $(package-y) $(package-m) $(NATIVE_M2_EXPERIMENTAL_RECIPES) devel/linux-uapi-headers))
$(curdir)/builddirs-default := . $(filter-out $(NATIVE_SATISFIED_BUILDDIRS),$(sort $(package-y) $(package-m)))

$(foreach bd,$(NATIVE_SATISFIED_BUILDDIRS),\
	$(eval $(curdir)/$(bd)/compile: ; @:) \
	$(eval .PHONY: $(curdir)/$(bd)/compile) \
	$(if $(findstring /,$(bd)),\
		$(eval $(curdir)/$(notdir $(bd))/compile: $(curdir)/$(bd)/compile) \
		$(eval .PHONY: $(curdir)/$(notdir $(bd))/compile)))

$(eval $(call subdir,$(curdir)))

package/feeds/packages/rust/compile package/feeds/video/llvm/compile package/feeds/packages/perl/compile: private export PKG_PREPARE_CONTENT_HASH := 1
# CPAN modules have independent Makefiles and do not build the interpreter.
package/feeds/packages/perl/compile: private export PKG_PREPARE_EXCLUDE := */lang/perl/perl-*/*
ifeq ($(strip $(QUILT)$(NO_DEPS)$(DEVELOPER)),)
package/feeds/video/llvm/compile: private native_compile_wrapper := python3 "$(SCRIPT_DIR)/native-compile-cache.py"
endif
package/devel/linux-uapi-headers/compile: export NATIVE_SELECT_PACKAGES := linux-uapi-headers

NATIVE_IMAGES_DIR ?= $(TOPDIR)/bin/systemd/targets/x86/64-glibc
NATIVE_KERNEL_DIR ?= $(NATIVE_WORK_DIR)/kernel
NATIVE_KERNEL_MANIFEST ?= $(NATIVE_KERNEL_DIR)/kernel-manifest.json

world: $(curdir)/compile
	@python3 "$(TOPDIR)/scripts/native-image.py" build \
		--repo "$(TOPDIR)" \
		--config "$(DOTCONFIG)" \
		--repo-dir "$(NATIVE_REPO_DIR)" \
		--work-dir "$(NATIVE_WORK_DIR)" \
		--kernel-manifest "$(NATIVE_KERNEL_MANIFEST)" \
		--m2-manifest "$(NATIVE_M2_DIR)/m2-manifest.json" \
		--root-manifest "$(NATIVE_ROOT_MANIFEST)" \
		--host-dir "$(NATIVE_HOST_DIR)" \
		--keys-dir "$(NATIVE_HOST_ROOT)/keys" \
		--output-dir "$(NATIVE_IMAGES_DIR)" \
		$(if $(NATIVE_IMAGE_OUTPUT),--output "$(NATIVE_IMAGE_OUTPUT)") \
		$(if $(NATIVE_IMAGE_MANIFEST),--manifest "$(NATIVE_IMAGE_MANIFEST)")

rolling-packages: $(curdir)/compile

rebuild-targets:
	+@python3 "$(SCRIPT_DIR)/native-release.py" rebuild-targets \
		--repo "$(TOPDIR)" --packages "$(NATIVE_REBUILD_PACKAGES)" \
		--packageinfo "$(TMP_DIR)/.packageinfo" --packages-dir "$(NATIVE_REPO_DIR)" \
		--make "$(MAKE)" --config "$(DOTCONFIG)"

.PHONY: world rolling-packages rebuild-targets

endif
