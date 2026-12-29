# SPDX-License-Identifier: GPL-2.0-only
#
# Copyright (C) 2007-2020 OpenWrt.org

PREP_MK= OPENWRT_BUILD= QUIET=0

export IS_TTY=$(if $(MAKE_TERMOUT),1,0)

include $(TOPDIR)/include/verbose.mk

ifeq ($(NATIVE_KERNEL_TRACK),1)
  ifeq ($(NATIVE_BUILD),1)
    $(error NATIVE_BUILD=1 cannot be combined with NATIVE_KERNEL_TRACK=1)
  endif
endif

ifeq ($(SDK),1)
  include $(TOPDIR)/include/version.mk
else ifeq ($(filter-out 0,$(MAKELEVEL))$(origin REVISION)$(origin SOURCE_DATE_EPOCH),$(MAKELEVEL)environmentenvironment)
  # Recursive calls of the top-level Makefile get both from its environment.
else
  REVISION:=$(shell $(TOPDIR)/scripts/getver.sh)
  SOURCE_DATE_EPOCH:=$(shell $(TOPDIR)/scripts/get_source_date_epoch.sh)
endif

export REVISION
export SOURCE_DATE_EPOCH
export GIT_CONFIG_PARAMETERS='core.autocrlf=false'
export GIT_ASKPASS:=/bin/true
export MAKE_JOBSERVER=$(filter --jobserver%,$(MAKEFLAGS))
ifneq ($(filter-out 0,$(MAKELEVEL))$(origin GNU_HOST_NAME),$(MAKELEVEL)environment)
  GNU_HOST_NAME:=$(shell $(TOPDIR)/scripts/config.guess)
endif
export GNU_HOST_NAME
export HOST_OS:=$(shell uname)
export HOST_ARCH:=$(shell uname -m)

ifeq ($(HOST_OS),Darwin)
  ifneq ($(filter /Applications/Xcode.app/% /Library/Developer/%,$(MAKE)),)
    $(error Please use a newer version of GNU make. The version shipped by Apple is not supported)
  endif
endif

# prevent perforce from messing with the patch utility
unexport P4PORT P4USER P4CONFIG P4CLIENT

# prevent user defaults for quilt from interfering
unexport QUILT_PATCHES QUILT_PATCH_OPTS

unexport C_INCLUDE_PATH CROSS_COMPILE ARCH

# prevent distro default LPATH from interfering
unexport LPATH

# prevent user settings for cargo, rustc and sccache from interfering
unexport $(foreach v,$(filter CARGO CARGO_% RUST% SCCACHE_%,$(.VARIABLES)), \
	$(if $(filter environment,$(origin $(v))),$(v)))

# make sure that a predefined CFLAGS variable does not disturb packages
export CFLAGS=
export LDFLAGS=

empty:=
space:= $(empty) $(empty)
path:=$(subst :,$(space),$(PATH))
path:=$(filter-out .%,$(path))
path:=$(subst $(space),:,$(path))
export ORIG_PATH:=$(if $(ORIG_PATH),$(ORIG_PATH),$(PATH))
export PATH:=$(path)
export STAGING_DIR_HOST:=$(if $(STAGING_DIR),$(abspath $(STAGING_DIR)/../host),$(TOPDIR)/staging_dir/host)

unexport TAR_OPTIONS

SCAN_COOKIE?=$(shell echo $$$$)
export SCAN_COOKIE

ifeq ($(NATIVE_KERNEL_TRACK),1)

ifeq ($(FORCE),)
  .config scripts/config/conf scripts/config/mconf: $(STAGING_DIR_HOST)/.prereq-build
endif

SUBMAKE:=umask 022; $(SUBMAKE)

ULIMIT_FIX=_limit=`ulimit -n`; [ "$$_limit" = "unlimited" -o "$$_limit" -ge 1024 ] || ulimit -n 1024;

prepare-mk: $(STAGING_DIR_HOST)/.prereq-build FORCE ;

ifdef SDK
  IGNORE_PACKAGES = linux
endif

_ignore = $(foreach p,$(IGNORE_PACKAGES),--ignore $(p))

# package/kernel/linux names these files in SCAN_DEPS, including the
# modules/*.mk files a modules.mk includes, and the compatibility registry
# is read by the package scan although it sits outside package Makefiles.
SCAN_DEPS_packageinfo:=target/linux/*/modules.mk target/linux/feeds/*/modules.mk \
	target/linux/*/modules/*.mk target/linux/feeds/*/modules/*.mk \
	configs/apk-migrations.json scripts/apk-migrations.py

# $(1): scan target, $(2): scan directory, $(3): scan depth
SCAN_STAMP=tmp/info/.scan-$(1).stamp
scan_unchanged=[ -f $(SCAN_STAMP) ] && \
	[ -z "$$(find -L $(2) -maxdepth $(3) \( -type d -o -name Makefile -o -name '*.mk' -o -name 'config-*' -o -name 'kernel-*' \) \
		-newer $(SCAN_STAMP) -print -quit 2>/dev/null)" ] && \
	[ -z "$$(find include rules.mk .config $(SCAN_DEPS_$(1)) -maxdepth 1 \
		\( -name '*.mk' -o -name .config -o -name '*.json' -o -name '*.py' \) \
		-newer $(SCAN_STAMP) -print -quit 2>/dev/null)" ]

# $(1): output file, $(2): package-metadata.pl command
tmpinfo_gen=[ $(1) -nt tmp/.packageinfo ] && [ $(1) -nt scripts/package-metadata.pl ] && \
	[ $(1) -nt scripts/metadata.pm ] || \
	{ out=$$(mktemp "$(1).XXXXXX") && trap 'rm -f "$$out"' EXIT && \
	./scripts/package-metadata.pl $(2) tmp/.packageinfo > "$$out" && mv "$$out" $(1); }

prepare-tmpinfo: FORCE
	@+$(MAKE) -r -s $(STAGING_DIR_HOST)/.prereq-build $(PREP_MK)
	mkdir -p tmp/info feeds
	[ -e $(TOPDIR)/feeds/base ] || ln -sf ../package $(TOPDIR)/feeds/base
	+$(call scan_unchanged,packageinfo,package,5) || { \
		$(_SINGLE)$(NO_TRACE_MAKE) -j1 -r -s -f include/scan.mk SCAN_TARGET="packageinfo" SCAN_DIR="package" SCAN_NAME="package" SCAN_DEPTH=5 SCAN_EXTRA="" && \
		touch $(call SCAN_STAMP,packageinfo); }
	+$(call scan_unchanged,targetinfo,target/linux,3) || { \
		$(_SINGLE)$(NO_TRACE_MAKE) -j1 -r -s -f include/scan.mk SCAN_TARGET="targetinfo" SCAN_DIR="target/linux" SCAN_NAME="target" SCAN_DEPTH=3 SCAN_EXTRA="" SCAN_MAKEOPTS="TARGET_BUILD=1" && \
		touch $(call SCAN_STAMP,targetinfo); }
	for type in package target; do \
		f=tmp/.$${type}info; t=tmp/.config-$${type}.in; \
		[ "$$t" -nt "$$f" ] && [ "$$t" -nt "scripts/$${type}-metadata.pl" ] && \
		[ "$$t" -nt scripts/metadata.pm ] || \
		{ out=$$(mktemp "$$t.XXXXXX") && trap 'rm -f "$$out"' EXIT && \
			./scripts/$${type}-metadata.pl $(_ignore) config "$$f" > "$$out" && mv "$$out" "$$t"; } || exit 1; \
	done
	./scripts/feeds feed_config > tmp/.config-feeds.in.new
	cmp -s tmp/.config-feeds.in.new tmp/.config-feeds.in && rm -f tmp/.config-feeds.in.new || \
		mv tmp/.config-feeds.in.new tmp/.config-feeds.in
	$(call tmpinfo_gen,tmp/.packagedeps,mk)
	$(call tmpinfo_gen,tmp/.packageauxvars,pkgaux)
	$(call tmpinfo_gen,tmp/.packageusergroup,usergroup)
	touch $(TOPDIR)/tmp/.build

.config: ./scripts/config/conf $(if $(CONFIG_HAVE_DOT_CONFIG),,prepare-tmpinfo)
	@+if [ \! -e .config ] || ! grep CONFIG_HAVE_DOT_CONFIG .config >/dev/null; then \
		[ -e $(HOME)/.openwrt/defconfig ] && cp $(HOME)/.openwrt/defconfig .config; \
		$(_SINGLE)$(NO_TRACE_MAKE) menuconfig $(PREP_MK); \
	fi

ifeq ($(RECURSIVE_DEP_IS_ERROR),1)
  KCONF_FLAGS=--fatalrecursive
endif
ifneq ($(DISTRO_PKG_CONFIG),)
scripts/config/%onf: export PATH:=$(dir $(DISTRO_PKG_CONFIG)):$(PATH)
endif
scripts/config/%onf: CFLAGS+= -O2
scripts/config/%onf: FORCE
	@$(_SINGLE)$(SUBMAKE) $(if $(findstring s,$(OPENWRT_VERBOSE)),,-s) \
		-C scripts/config $(notdir $@)

$(eval $(call rdep,scripts/config,scripts/config/mconf))

config: scripts/config/conf prepare-tmpinfo FORCE
	[ -L .config ] && export KCONFIG_OVERWRITECONFIG=1; \
		$< $(KCONF_FLAGS) Config.in

config-clean: FORCE
	$(_SINGLE)$(NO_TRACE_MAKE) -C scripts/config clean

defconfig: scripts/config/conf prepare-tmpinfo FORCE
	touch .config
	@if [ ! -s .config -a -e $(HOME)/.openwrt/defconfig ]; then cp $(HOME)/.openwrt/defconfig .config; fi
	[ -L .config ] && export KCONFIG_OVERWRITECONFIG=1; \
		$< $(KCONF_FLAGS) --defconfig=.config Config.in

confdefault-y=allyes
confdefault-m=allmod
confdefault-n=allno
confdefault:=$(confdefault-$(CONFDEFAULT))

oldconfig: scripts/config/conf prepare-tmpinfo FORCE
	[ -L .config ] && export KCONFIG_OVERWRITECONFIG=1; \
		$< $(KCONF_FLAGS) --$(if $(confdefault),$(confdefault),old)config Config.in

menuconfig: scripts/config/mconf prepare-tmpinfo FORCE
	if [ \! -e .config -a -e $(HOME)/.openwrt/defconfig ]; then \
		cp $(HOME)/.openwrt/defconfig .config; \
	fi
	[ -L .config ] && export KCONFIG_OVERWRITECONFIG=1; \
		$< Config.in

nconfig: scripts/config/nconf prepare-tmpinfo FORCE
	if [ \! -e .config -a -e $(HOME)/.openwrt/defconfig ]; then \
		cp $(HOME)/.openwrt/defconfig .config; \
	fi
	[ -L .config ] && export KCONFIG_OVERWRITECONFIG=1; \
		$< Config.in

xconfig: scripts/config/qconf prepare-tmpinfo FORCE
	if [ \! -e .config -a -e $(HOME)/.openwrt/defconfig ]; then \
		cp $(HOME)/.openwrt/defconfig .config; \
	fi
	$< Config.in

prepare_kernel_conf: .config toolchain/install FORCE

ifeq ($(wildcard $(STAGING_DIR_HOST)/bin/quilt),)
  prepare_kernel_conf:
	@+$(SUBMAKE) -r tools/quilt/compile
else
  prepare_kernel_conf: ;
endif

kernel_oldconfig: prepare_kernel_conf
	$(_SINGLE)$(NO_TRACE_MAKE) -C target/linux oldconfig

ifneq ($(DISTRO_PKG_CONFIG),)
kernel_menuconfig: export PATH:=$(dir $(DISTRO_PKG_CONFIG)):$(PATH)
kernel_nconfig: export PATH:=$(dir $(DISTRO_PKG_CONFIG)):$(PATH)
kernel_xconfig: export PATH:=$(dir $(DISTRO_PKG_CONFIG)):$(PATH)
endif
kernel_menuconfig: prepare_kernel_conf
	$(_SINGLE)$(NO_TRACE_MAKE) -C target/linux menuconfig

kernel_nconfig: prepare_kernel_conf
	$(_SINGLE)$(NO_TRACE_MAKE) -C target/linux nconfig

kernel_xconfig: prepare_kernel_conf
	$(_SINGLE)$(NO_TRACE_MAKE) -C target/linux xconfig

$(STAGING_DIR_HOST)/.prereq-build: include/prereq-build.mk
	mkdir -p tmp
	@$(_SINGLE)$(NO_TRACE_MAKE) -j1 -r -s -f $(TOPDIR)/include/prereq-build.mk prereq 2>/dev/null || { \
		echo "Prerequisite check failed. Use FORCE=1 to override."; \
		false; \
	}
  ifneq ($(realpath $(TOPDIR)/include/prepare.mk),)
	@$(_SINGLE)$(NO_TRACE_MAKE) -j1 -r -s -f $(TOPDIR)/include/prepare.mk prepare 2>/dev/null || { \
		echo "Preparation failed."; \
		false; \
	}
  endif
	touch $@

printdb: FORCE
	@$(_SINGLE)$(NO_TRACE_MAKE) -p $@ V=99 DUMP_TARGET_DB=1 2>&1

ifndef SDK
  DOWNLOAD_DIRS = tools/download toolchain/download package/download target/download
else
  DOWNLOAD_DIRS = package/download
endif

CHECKOUT_LOCK_EXTRA:=$(if $(call qstrip,$(CONFIG_BINARY_FOLDER)),--extra-dir "$(call qstrip,$(CONFIG_BINARY_FOLDER))")
CHECKOUT_LOCK=python3 "$(TOPDIR)/scripts/checkout-lock.py" --tree "$(or $(NATIVE_KERNEL_CHECKOUT),$(TOPDIR))" $(CHECKOUT_LOCK_EXTRA)
run_checkout_locked=$(CHECKOUT_LOCK) --sh '$(subst ','\'',$(1))'

download: .config FORCE $(if $(wildcard $(STAGING_DIR_HOST)/bin/flock),,tools/flock/compile) $(if $(wildcard $(STAGING_DIR_HOST)/bin/zstd),,tools/zstd/compile)
	@+$(call run_checkout_locked,$(foreach dir,$(DOWNLOAD_DIRS),$(SUBMAKE) $(dir) || exit $$?;))

clean dirclean: .config
	@+$(call run_checkout_locked,$(SUBMAKE) -r $@)

prereq:: prepare-tmpinfo .config
	@+$(NO_TRACE_MAKE) -r -s $@

check: .config FORCE
	@+$(NO_TRACE_MAKE) -r -s $@ QUIET= V=s

val.% var.%: FORCE
	@+$(NO_TRACE_MAKE) -r -s $@ QUIET= V=s

WARN_PARALLEL_ERROR = $(if $(BUILD_LOG),,$(and $(filter -j,$(MAKEFLAGS)),$(findstring s,$(OPENWRT_VERBOSE))))

ifeq ($(SDK),1)

%::
	@+$(PREP_MK) $(NO_TRACE_MAKE) -r -s prereq
	@./scripts/config/conf $(KCONF_FLAGS) --defconfig=.config Config.in
	@+$(ULIMIT_FIX) $(SUBMAKE) -r $@

else

# The check if .config is in sync takes about a second. Skip it if the last
# check passed, and neither .config nor a Kconfig file changed since then.
CONFIG_CHECK_STAMP:=tmp/.config-check
CONFIG_CHECK_FILES:=.config Config.in config target toolchain package feeds \
	tmp/.config-package.in tmp/.config-target.in tmp/.config-feeds.in scripts/config/conf

define TOPLEVEL_DISPATCH_CMD
set -e; \
$(PREP_MK) $(NO_TRACE_MAKE) -r -s prereq; \
if [ ! -f "$(CONFIG_CHECK_STAMP)" ] || [ -n "$$(find $(CONFIG_CHECK_FILES) -newer "$(CONFIG_CHECK_STAMP)" \
	\( -name .config -o -name conf -o -name "*.in" -o -name "Config.*" \) -print -quit 2>/dev/null)" ]; then \
	mkdir -p tmp; \
	work=$$(mktemp -d tmp/config-check.XXXXXXXX); trap 'rm -rf "$$work"' EXIT; \
	touch "$$work/stamp"; cp .config "$$work/config"; \
	./scripts/config/conf $(KCONF_FLAGS) --defconfig="$$work/config" -w "$$work/config" Config.in >/dev/null; \
	./scripts/kconfig.pl ">" .config "$$work/config" > "$$work/diff"; \
	if grep -q CONFIG "$$work/diff"; then \
		rm -f "$(CONFIG_CHECK_STAMP)"; \
		printf "$(_R)WARNING: your configuration is out of sync. Please run make menuconfig, oldconfig or defconfig!$(_N)\n" >&2; \
	else \
		mv "$$work/stamp" "$(CONFIG_CHECK_STAMP)"; \
	fi; \
	rm -rf "$$work"; trap - EXIT; \
fi; \
$(ULIMIT_FIX) $(SUBMAKE) -r $@ $(if $(WARN_PARALLEL_ERROR), || { \
	printf "$(_R)Build failed - please re-run with -j1 to see the real error message$(_N)\n" >&2; \
	false; \
} )
endef

%::
	@+$(CHECKOUT_LOCK) --sh '$(subst ','\'',$(TOPLEVEL_DISPATCH_CMD))'

endif

# update all feeds, re-create index files, install symlinks
package/symlinks:
	./scripts/feeds update -a
	./scripts/feeds install -a

# re-create index files, install symlinks
package/symlinks-install:
	./scripts/feeds update -i
	./scripts/feeds install -a

# remove all symlinks, don't touch ./feeds
package/symlinks-clean:
	./scripts/feeds uninstall -a

help:
	cat README.md

native-host: FORCE
	@$(CHECKOUT_LOCK) -- python3 "$(TOPDIR)/scripts/native-host.py" \
		--repo "$(TOPDIR)" \
		$(if $(NATIVE_HOST_OUTPUT_DIR),--output-dir "$(NATIVE_HOST_OUTPUT_DIR)") \
		$(if $(NATIVE_SEED_DIR),--seed-dir "$(NATIVE_SEED_DIR)") \
		$(if $(NATIVE_M2_DIR),--m2-dir "$(NATIVE_M2_DIR)") \
		$(if $(NATIVE_KEY_DIR),--key-dir "$(NATIVE_KEY_DIR)") \
		$(if $(filter 1,$(NATIVE_HOST_BOOTSTRAP)),--bootstrap-from-source,--from-seed) \
		$(if $(filter 1,$(NATIVE_GENERATE_NEW_KEYS)),--generate-new-keys) \
		$(if $(NATIVE_JOBS),--jobs "$(NATIVE_JOBS)") \
		$(if $(findstring s,$(OPENWRT_VERBOSE)),--verbose)

native-seed: FORCE
	@$(CHECKOUT_LOCK) -- python3 "$(TOPDIR)/scripts/native-seed.py" \
		--repo "$(TOPDIR)" \
		$(if $(NATIVE_SEED_DIR),--output-dir "$(NATIVE_SEED_DIR)") \
		$(if $(NATIVE_JOBS),--jobs "$(NATIVE_JOBS)") \
		$(if $(findstring s,$(OPENWRT_VERBOSE)),--verbose)

native-m2: FORCE
	@$(CHECKOUT_LOCK) -- python3 "$(TOPDIR)/scripts/native-m2.py" \
		--repo "$(TOPDIR)" $(if $(NATIVE_CONFIG),--config "$(NATIVE_CONFIG)") \
		$(if $(NATIVE_SEED_DIR),--seed-dir "$(NATIVE_SEED_DIR)") \
		$(if $(NATIVE_M2_DIR),--output-dir "$(NATIVE_M2_DIR)") \
		$(if $(NATIVE_JOBS),--jobs "$(NATIVE_JOBS)") \
		$(if $(NATIVE_M2_PHASE),--phase "$(NATIVE_M2_PHASE)")

native-m3-refresh: FORCE
	@$(CHECKOUT_LOCK) -- python3 "$(TOPDIR)/scripts/native-root.py" refresh-m3 \
		--repo "$(TOPDIR)" \
		$(if $(NATIVE_M2_DIR),--m2-dir "$(NATIVE_M2_DIR)") \
		$(if $(NATIVE_M3_DIR),--output-dir "$(NATIVE_M3_DIR)") \
		$(foreach p,$(NATIVE_REFRESH_PKGS),--add-pkg "$(p)") \
		$(foreach d,$(NATIVE_REFRESH_REPOS),--stage-packages-dir "$(d)")

native-shell: FORCE
	@$(CHECKOUT_LOCK) -- python3 "$(TOPDIR)/scripts/native-run.py" \
		--repo "$(TOPDIR)" \
		--interactive \
		$(if $(NATIVE_SHELL_STAGE),--stage "$(NATIVE_SHELL_STAGE)",$(if $(wildcard $(or $(NATIVE_SEED_DIR),$(TOPDIR)/build_dir/native-m3)/m3-manifest.json),--stage m3,--stage m3-wave1)) \
		$(if $(NATIVE_SEED_DIR),--seed-dir "$(NATIVE_SEED_DIR)") \
		$(if $(NATIVE_WORK_DIR),--work "$(NATIVE_WORK_DIR)") \
		$(foreach p,$(NATIVE_OVERLAY_PKGS),--overlay-pkg "$(p)") \
		-- /usr/bin/bash

distclean:
	@$(call run_checkout_locked,[ ! -d build_dir/native-seed ] || chmod -R u+rwX build_dir/native-seed 2>/dev/null || true; [ ! -d build_dir/native-m2 ] || { chmod -R u+rwX build_dir/native-m2 2>/dev/null || true; rm -rf build_dir/native-m2 2>/dev/null || unshare --user --map-root-user rm -rf build_dir/native-m2; }; rm -rf bin build_dir .ccache .sccache .config* dl feeds key-build* logs package/feeds target/linux/feeds staging_dir tmp && $(SUBMAKE) -C scripts/config clean)

ifeq ($(findstring v,$(DEBUG)),)
  .SILENT: symlinkclean clean dirclean distclean config-clean download help tmpinfo-clean .config scripts/config/mconf scripts/config/conf menuconfig $(STAGING_DIR_HOST)/.prereq-build tmp/.prereq-package prepare-tmpinfo
endif
.PHONY: help FORCE native-host native-seed native-m2 native-m3-refresh native-shell
.NOTPARALLEL:

else # Native unified userspace toplevel orchestration

NATIVE_WORK_DIR ?= $(TOPDIR)/build_dir/native
NATIVE_ROOT_DIR ?= $(TOPDIR)/build_dir/native-root
NATIVE_ROOT_MANIFEST ?= $(TOPDIR)/build_dir/native-root.manifest.json
NATIVE_HOST_ROOT ?= $(TOPDIR)/build_dir/native-host
export STAGING_DIR_HOST := $(NATIVE_HOST_ROOT)/staging_dir/host
NATIVE_M2_DIR ?= $(TOPDIR)/build_dir/native-m2
NATIVE_KERNEL_DIR ?= $(NATIVE_WORK_DIR)/kernel
NATIVE_KERNEL_MANIFEST ?= $(NATIVE_KERNEL_DIR)/kernel-manifest.json
NATIVE_REPO_DIR ?= $(TOPDIR)/bin/systemd/packages/x86_64
NATIVE_IMAGES_DIR ?= $(TOPDIR)/bin/systemd/targets/x86/64-glibc
export NATIVE_HOST_ROOT NATIVE_M2_DIR

NATIVE_MAKE_J := $(patsubst -j%,%,$(filter -j%,$(MAKEFLAGS)))
NATIVE_EFFECTIVE_JOBS := $(or $(NATIVE_JOBS),$(filter-out -j,$(NATIVE_MAKE_J)),$(shell nproc))
# Preparation is sequential. Carry only the outer FIFO into the kernel batch,
# without inheriting command-line variables from the parent Make.
NATIVE_PREP_ENV = MAKEFLAGS= OPENWRT_VERBOSE="$(OPENWRT_VERBOSE)" NATIVE_KERNEL_JOBSERVER="$(filter --jobserver-auth=fifo:%,$(MAKEFLAGS))"
NATIVE_PREP_VARS := \
	NATIVE_WORK_DIR="$(NATIVE_WORK_DIR)" \
	NATIVE_ROOT_DIR="$(NATIVE_ROOT_DIR)" \
	NATIVE_ROOT_MANIFEST="$(NATIVE_ROOT_MANIFEST)" \
	NATIVE_HOST_ROOT="$(NATIVE_HOST_ROOT)" \
	NATIVE_M2_DIR="$(NATIVE_M2_DIR)" \
	NATIVE_KERNEL_DIR="$(NATIVE_KERNEL_DIR)" \
	NATIVE_KERNEL_MANIFEST="$(NATIVE_KERNEL_MANIFEST)" \
	NATIVE_REPO_DIR="$(NATIVE_REPO_DIR)" \
	NATIVE_IMAGES_DIR="$(NATIVE_IMAGES_DIR)" \
	NATIVE_JOBS="$(NATIVE_EFFECTIVE_JOBS)" \
	$(if $(NATIVE_KERNEL_PLAN),NATIVE_KERNEL_PLAN="$(NATIVE_KERNEL_PLAN)") \
	$(if $(NATIVE_CONFIG),NATIVE_CONFIG="$(NATIVE_CONFIG)") \
	$(if $(NATIVE_SEED_DIR),NATIVE_SEED_DIR="$(NATIVE_SEED_DIR)") \
	$(if $(NATIVE_EXTRA_PACKAGES),NATIVE_EXTRA_PACKAGES="$(NATIVE_EXTRA_PACKAGES)") \
	$(if $(NATIVE_REBUILD_PACKAGES),NATIVE_REBUILD_PACKAGES="$(NATIVE_REBUILD_PACKAGES)") \
	$(if $(NATIVE_ALLOW_M2_EXPERIMENTAL),NATIVE_ALLOW_M2_EXPERIMENTAL="$(NATIVE_ALLOW_M2_EXPERIMENTAL)")

CHECKOUT_LOCK := python3 "$(TOPDIR)/scripts/checkout-lock.py" --tree "$(TOPDIR)" \
	$(if $(filter 1,$(NATIVE_LOCK_NONBLOCKING)),--nonblocking)

.PHONY: FORCE help defconfig menuconfig oldconfig nconfig config config-clean \
	prepare-mk \
	native-host native-bootstrap native-root-refresh native-kernel kernel-tree images native-shell \
	package/symlinks package/symlinks-install package/symlinks-clean \
	clean dirclean distclean
FORCE: ;

help:
	@echo "Native OpenWrt x86_64 build targets:"
	@echo "  make defconfig | menuconfig | oldconfig | nconfig"
	@echo "  make -j16 [world]"
	@echo "  make package/<path>/{compile,clean,prepare,refresh}"
	@echo "  make native-host | native-bootstrap | native-root-refresh | native-kernel | kernel-tree | images | native-shell"
	@echo "  make native-disk-usage | native-prune [NATIVE_DRY_RUN=1]"
	@echo "  Add V=s to show recipe commands and dependency diagnostics."

NATIVE_DRY_RUN := $(if $(filter-out -%,$(firstword $(MAKEFLAGS))),$(if $(findstring n,$(firstword $(MAKEFLAGS))),1))

defconfig menuconfig oldconfig nconfig config: FORCE
ifeq ($(NATIVE_DRY_RUN),1)
	@echo "native: $@"
else
	@+$(CHECKOUT_LOCK) -- \
		/bin/sh -ec 'umask 022; $(NATIVE_PREP_ENV) exec "$$0" -r -s -f "$(TOPDIR)/Makefile" NATIVE_PREP_MODE=1 $(NATIVE_PREP_VARS) "native-$@"' "$(MAKE)"
endif

config-clean: FORCE
ifeq ($(NATIVE_DRY_RUN),1)
	@echo "native: config-clean"
else
	@$(_SINGLE)$(NO_TRACE_MAKE) -C scripts/config clean
endif

native-host: FORCE
	@$(CHECKOUT_LOCK) -- python3 "$(TOPDIR)/scripts/native-host.py" \
		--repo "$(TOPDIR)" \
		--output-dir "$(or $(NATIVE_HOST_OUTPUT_DIR),$(NATIVE_HOST_ROOT))" \
		$(if $(NATIVE_M2_DIR),--m2-dir "$(NATIVE_M2_DIR)") \
		$(if $(NATIVE_KEY_DIR),--key-dir "$(NATIVE_KEY_DIR)") \
		--bootstrap-from-source \
		$(if $(filter 1,$(NATIVE_GENERATE_NEW_KEYS)),--generate-new-keys) \
		$(if $(NATIVE_JOBS),--jobs "$(NATIVE_JOBS)") \
		$(if $(findstring s,$(OPENWRT_VERBOSE)),--verbose)

native-root-refresh: FORCE
	@$(CHECKOUT_LOCK) -- python3 "$(TOPDIR)/scripts/native-root.py" refresh-root \
		--repo "$(TOPDIR)" \
		--m2-dir "$(NATIVE_M2_DIR)" \
		--root-dir "$(NATIVE_ROOT_DIR)" \
		--root-manifest "$(NATIVE_ROOT_MANIFEST)" \
		--repo-dir "$(NATIVE_REPO_DIR)" \
		$(if $(filter 1,$(NATIVE_ROOT_FORCE)),--force) \
		$(if $(filter 1,$(NATIVE_LOCK_NONBLOCKING)),--nonblocking) \
		$(foreach p,$(NATIVE_REFRESH_PKGS),--add-pkg "$(p)")

native-bootstrap: FORCE
ifeq ($(NATIVE_DRY_RUN),1)
	@echo "native: native-prep-bootstrap"
else
	+@$(CHECKOUT_LOCK) -- env $(NATIVE_PREP_ENV) $(MAKE) -r -s NATIVE_PREP_MODE=1 $(NATIVE_PREP_VARS) native-prep-bootstrap
endif

.PHONY: kernel-tools
kernel-tools: KERNEL_PREP_TARGET=native-prep-kernel-tools
native-kernel kernel-tree kernel-tools: FORCE
ifeq ($(NATIVE_DRY_RUN),1)
	@echo "native: $@"
else
	+@$(CHECKOUT_LOCK) -- env $(NATIVE_PREP_ENV) $(MAKE) -r -s NATIVE_PREP_MODE=1 $(NATIVE_PREP_VARS) $(or $(KERNEL_PREP_TARGET),native-prep-kernel)
endif

images: FORCE
	@$(CHECKOUT_LOCK) -- python3 "$(TOPDIR)/scripts/native-image.py" build \
		--repo "$(TOPDIR)" \
		--config "$(NATIVE_WORK_DIR)/tmp/.effective.config" \
		--repo-dir "$(NATIVE_REPO_DIR)" \
		--work-dir "$(NATIVE_WORK_DIR)" \
		--kernel-manifest "$(NATIVE_KERNEL_MANIFEST)" \
		$(if $(wildcard $(NATIVE_ROOT_MANIFEST)),--root-manifest "$(NATIVE_ROOT_MANIFEST)") \
		$(if $(wildcard $(NATIVE_M2_DIR)/m2-manifest.json),--m2-manifest "$(NATIVE_M2_DIR)/m2-manifest.json") \
		--host-dir "$(NATIVE_HOST_ROOT)/staging_dir/host" \
		--keys-dir "$(NATIVE_HOST_ROOT)/keys" \
		--output-dir "$(NATIVE_IMAGES_DIR)" \
		$(if $(NATIVE_IMAGE_OUTPUT),--output "$(NATIVE_IMAGE_OUTPUT)") \
		$(if $(NATIVE_IMAGE_MANIFEST),--manifest "$(NATIVE_IMAGE_MANIFEST)")

native-shell: FORCE
	@python3 "$(TOPDIR)/scripts/native-run.py" \
		--repo "$(TOPDIR)" \
		--stage native --root-dir "$(NATIVE_ROOT_DIR)" --root-manifest "$(NATIVE_ROOT_MANIFEST)" \
		--repo-dir "$(NATIVE_REPO_DIR)" \
		--interactive \
		$(if $(NATIVE_WORK_DIR_SHELL),--work "$(NATIVE_WORK_DIR_SHELL)") \
		$(foreach p,$(NATIVE_OVERLAY_PKGS),--overlay-pkg "$(p)") \
		-- /usr/bin/bash

package/symlinks:
	./scripts/feeds update -a
	./scripts/feeds install -a

package/symlinks-install:
	./scripts/feeds update -i
	./scripts/feeds install -a

package/symlinks-clean:
	./scripts/feeds uninstall -a

# scripts/feeds scans recipe metadata before the native host tools exist.
prepare-mk: ;

NATIVE_MAINTENANCE = $(CHECKOUT_LOCK) -- python3 "$(TOPDIR)/scripts/native-prune.py" \
	--work "$(NATIVE_WORK_DIR)" --repo "$(NATIVE_REPO_DIR)" --mode "$@" \
	--kernel "$(NATIVE_KERNEL_DIR)" --manifest "$(NATIVE_KERNEL_MANIFEST)" \
	--protect "$(NATIVE_HOST_ROOT)" --protect "$(NATIVE_M2_DIR)" \
	$(if $(filter native-%,$@),--protect "$(NATIVE_IMAGES_DIR)" --protect "$(NATIVE_ROOT_DIR)" --protect "$(NATIVE_ROOT_MANIFEST)") \
	$(if $(filter 1,$(NATIVE_DRY_RUN)),,$(if $(filter native-disk-usage,$@),,--apply))

clean: FORCE
	@$(NATIVE_MAINTENANCE) --clean "$(NATIVE_IMAGES_DIR)"

dirclean: clean
ifeq ($(NATIVE_DRY_RUN),1)
	@echo "native: dirclean"
else
	@$(_SINGLE)$(NO_TRACE_MAKE) -C scripts/config clean
endif

distclean: FORCE
ifeq ($(NATIVE_DRY_RUN),1)
	@echo "native: distclean"
else
	@$(NATIVE_MAINTENANCE) --clean "$(NATIVE_IMAGES_DIR)" --clean "$(NATIVE_REPO_DIR)" --clean "$(NATIVE_ROOT_DIR)" --clean "$(NATIVE_ROOT_MANIFEST)"
	@$(_SINGLE)$(NO_TRACE_MAKE) -C scripts/config clean
endif

NATIVE_PRUNE_TARGETS := native-disk-usage native-prune native-prune-kernel native-prune-deep
.PHONY: $(NATIVE_PRUNE_TARGETS)
$(NATIVE_PRUNE_TARGETS): FORCE
	@$(NATIVE_MAINTENANCE)

NATIVE_AMD64_TARGETS := native-kernel-config native-kernel-check native-kernel-menuconfig native-kernel-savedefconfig native-kernel-amd64
.PHONY: $(NATIVE_AMD64_TARGETS)
$(NATIVE_AMD64_TARGETS): FORCE
	@$(CHECKOUT_LOCK) -- env MAKEFLAGS= python3 "$(TOPDIR)/scripts/native-amd64.py" \
		$(if $(filter native-kernel-amd64,$@),build,$(patsubst native-kernel-%,%,$@)) \
		--work "$(NATIVE_WORK_DIR)" --host "$(NATIVE_HOST_ROOT)" --repo "$(NATIVE_REPO_DIR)" \
		--root "$(NATIVE_ROOT_DIR)" --manifest "$(NATIVE_ROOT_MANIFEST)" \
		--jobs "$(NATIVE_EFFECTIVE_JOBS)" --config "$(NATIVE_KERNEL_DIR)/config" \
		--sequence "$(or $(NATIVE_AMD64_SEQUENCE),1)"

NATIVE_EXPLICIT_TOPLEVEL := $(NATIVE_AMD64_TARGETS) $(NATIVE_PRUNE_TARGETS) help defconfig menuconfig oldconfig nconfig config config-clean \
	prepare-mk prepare-tmpinfo kernel-tools native-host native-bootstrap native-root-refresh native-kernel kernel-tree images native-shell \
	package/symlinks package/symlinks-install package/symlinks-clean \
	clean dirclean distclean

.PHONY: prepare-tmpinfo
prepare-tmpinfo: FORCE
ifeq ($(NATIVE_DRY_RUN),1)
	@echo "native: $@"
else
	+@$(CHECKOUT_LOCK) -- $(MAKE) -r -s OPENWRT_BUILD=1 NATIVE_PREP_MODE=1 \
		$(NATIVE_PREP_VARS) native-prep-kconfig
endif

NATIVE_GOALS := $(if $(MAKECMDGOALS),$(filter-out $(NATIVE_EXPLICIT_TOPLEVEL),$(MAKECMDGOALS)),world)
NATIVE_COMPILE_GOALS := $(filter world rolling-packages rebuild-targets %/compile,$(NATIVE_GOALS))
NATIVE_FIRST_GOAL := $(firstword $(NATIVE_GOALS))
NATIVE_REST_GOALS := $(wordlist 2,$(words $(NATIVE_GOALS)),$(NATIVE_GOALS))
NATIVE_PREP_TARGET := $(if $(filter world rolling-packages,$(NATIVE_COMPILE_GOALS)),native-prep-world,$(if $(NATIVE_COMPILE_GOALS),native-prep))

ifneq ($(NATIVE_FIRST_GOAL),)
$(NATIVE_FIRST_GOAL): FORCE
ifeq ($(NATIVE_DRY_RUN),1)
	@echo "native: $(NATIVE_PREP_TARGET) $(NATIVE_GOALS)"
else ifeq ($(filter-out package/%/clean,$(NATIVE_GOALS)),)
ifeq ($(wildcard $(NATIVE_WORK_DIR)),)
	@:
else
	@+$(CHECKOUT_LOCK) -- $(MAKE) -r --no-print-directory $(NATIVE_GOALS)
endif
else
	@+$(CHECKOUT_LOCK) -- \
		/bin/sh -ec ' \
			umask 022; \
			if [ -n "$(NATIVE_PREP_TARGET)" ]; then \
				printf "Preparing native build for %s\n" "$(NATIVE_GOALS)"; \
				$(NATIVE_PREP_ENV) "$$0" -r -s -f "$(TOPDIR)/Makefile" NATIVE_PREP_MODE=1 $(NATIVE_PREP_VARS) "$(NATIVE_PREP_TARGET)"; \
				set -- NATIVE_CONFIG="$(NATIVE_WORK_DIR)/tmp/.effective.config"; \
			elif [ ! -f "$(NATIVE_WORK_DIR)/tmp/.packagedeps" ]; then \
				$(NATIVE_PREP_ENV) "$$0" -r -s -f "$(TOPDIR)/Makefile" NATIVE_PREP_MODE=1 $(NATIVE_PREP_VARS) native-prep-maintenance; \
			fi; \
			exec "$$0" -r --no-print-directory -f "$(TOPDIR)/Makefile" $(filter-out NATIVE_CONFIG=%,$(NATIVE_PREP_VARS)) "$$@" $(NATIVE_GOALS) \
		' "$(MAKE)"
endif

$(NATIVE_REST_GOALS): $(NATIVE_FIRST_GOAL)
	@:

.PHONY: $(NATIVE_GOALS)
endif

.NOTPARALLEL:

endif # NATIVE_KERNEL_TRACK

