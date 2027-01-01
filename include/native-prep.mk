# SPDX-License-Identifier: GPL-2.0-only
#
# Native userspace metadata scan, Kconfig, and workspace preparation rules.
# Included from top-level Makefile when OPENWRT_BUILD=1 and NATIVE_PREP_MODE=1.

.PHONY: FORCE native-prep-kconfig native-defconfig native-menuconfig native-oldconfig native-nconfig native-config native-prep native-prep-world
FORCE: ;

NATIVE_TMP_DIR := $(NATIVE_WORK_DIR)/tmp
NATIVE_ROOT_DIR ?= $(TOPDIR)/build_dir/native-root
NATIVE_ROOT_MANIFEST ?= $(TOPDIR)/build_dir/native-root.manifest.json
NATIVE_HOST_ROOT ?= $(TOPDIR)/build_dir/native-host
NATIVE_HOST_DIR := $(NATIVE_HOST_ROOT)/staging_dir/host
export OPENWRT_KCONFIG_HOSTCXX := $(or $(wildcard $(NATIVE_HOST_DIR)/bin/g++),g++)
NATIVE_M2_DIR ?= $(TOPDIR)/build_dir/native-m2
NATIVE_M2_MANIFEST := $(NATIVE_M2_DIR)/m2-manifest.json
NATIVE_REPO_DIR ?= $(TOPDIR)/bin/systemd/packages/x86_64
NATIVE_CONFIG_FILE := $(if $(NATIVE_CONFIG),$(if $(filter /%,$(NATIVE_CONFIG)),$(NATIVE_CONFIG),$(TOPDIR)/$(NATIVE_CONFIG)),$(TOPDIR)/.config)

NATIVE_SCAN_STAMP := $(NATIVE_TMP_DIR)/info/.scan-packageinfo.stamp
NATIVE_TARGET_SCAN_STAMP := $(NATIVE_TMP_DIR)/info/.scan-targetinfo.stamp
NATIVE_SCAN_CONFIG_KEY := $(NATIVE_TMP_DIR)/info/.scan-config.key
NATIVE_PACKAGEDEPS_KEY := $(NATIVE_TMP_DIR)/.packagedeps.key
NATIVE_REQUESTED_PACKAGES := $(sort $(NATIVE_EXTRA_PACKAGES) $(NATIVE_REBUILD_PACKAGES))
NATIVE_CPP_CACHE ?= 1
native_cpp_cache = $(if $(strip $(NATIVE_BOOTSTRAP_STAGE)$(NATIVE_KERNEL_PHASE)$(NATIVE_KERNEL_TOOLS)$(filter 1,$(NATIVE_ALLOW_M2_EXPERIMENTAL))),0,$(NATIVE_CPP_CACHE))
NATIVE_SCAN_DEPS := include rules.mk configs/apk-migrations.json configs/native-apk-releases.mk scripts/apk-migrations.py \
	target/linux/generic/kernel-* target/linux/*/modules.mk target/linux/*/modules/*.mk feeds/*/*.mk
NATIVE_GIT_FEEDS := $(patsubst %/.git,%,$(wildcard feeds/*/.git))

KCONF_FLAGS := --fatalrecursive
confdefault-y := allyes
confdefault-m := allmod
confdefault-n := allno
confdefault := $(confdefault-$(CONFDEFAULT))

define native_build_kconfig_tool
	@if [ ! -x "$(TOPDIR)/scripts/config/$(1)" ]; then \
		PATH="$(if $(DISTRO_PKG_CONFIG),$(dir $(DISTRO_PKG_CONFIG)):)$(ORIG_PATH)" \
		CFLAGS="-O2" MAKEFLAGS= $(MAKE) -s -C "$(TOPDIR)/scripts/config" $(1); \
	fi
endef

define native_sync_scan_config_key
	@mkdir -p "$(NATIVE_TMP_DIR)/info" "$(TOPDIR)/feeds"
	@[ -e "$(TOPDIR)/feeds/base" ] || ln -sf ../package "$(TOPDIR)/feeds/base"
	@tmp=$$(mktemp "$(NATIVE_SCAN_CONFIG_KEY).XXXXXX"); \
	trap 'rm -f "$$tmp"' EXIT; \
	{ \
		printf 'native=1\n'; \
		if [ -f "$(NATIVE_CONFIG_FILE)" ]; then \
			grep -v '^CONFIG_PACKAGE_' "$(NATIVE_CONFIG_FILE)" | grep -v '^# CONFIG_PACKAGE_' || true; \
		fi; \
	} > "$$tmp"; \
	if [ ! -f "$(NATIVE_SCAN_CONFIG_KEY)" ] || ! cmp -s "$$tmp" "$(NATIVE_SCAN_CONFIG_KEY)"; then \
		mv "$$tmp" "$(NATIVE_SCAN_CONFIG_KEY)"; \
		rm -f "$(NATIVE_SCAN_STAMP)" "$(NATIVE_TARGET_SCAN_STAMP)"; \
	else \
		rm -f "$$tmp"; \
	fi
endef

# A recursive scan reuses its inventory across Make restarts. Drop only
# that inventory when the outer freshness check asks for a new scan.
# The per-recipe fragments remain reusable, including after a feed removal.
native_refresh_scan_list = rm -f "$(NATIVE_TMP_DIR)/info/.files-$(1)-native" \
	"$(NATIVE_TMP_DIR)/info/.overrides-$(1)-native"

define native_scan_packageinfo
	@if [ ! -f "$(NATIVE_SCAN_STAMP)" ] || [ ! -f "$(NATIVE_TMP_DIR)/.packageinfo" ] || \
	    [ -n "$$(find -L package -maxdepth 5 \( -type d -o -name Makefile -o -name '*.mk' \) -newer "$(NATIVE_SCAN_STAMP)" -print -quit 2>/dev/null)" ] || \
	    [ -n "$$(find package/feeds -type l -newer "$(NATIVE_SCAN_STAMP)" -print -quit 2>/dev/null)" ] || \
	    $(if $(NATIVE_GIT_FEEDS),[ -n "$$(find $(NATIVE_GIT_FEEDS) -name .git -prune -o \( -type d -o -name '*.mk' \) -newer "$(NATIVE_SCAN_STAMP)" -print -quit)" ] ||) \
	    [ -n "$$(find $(NATIVE_SCAN_DEPS) -maxdepth 1 \( -name '*.mk' -o -name '*.json' -o -name '*.py' -o -name 'kernel-*' \) -newer "$(NATIVE_SCAN_STAMP)" -print -quit 2>/dev/null)" ]; then \
		$(call native_refresh_scan_list,packageinfo) && \
		$(MAKE) -j1 -r -s -f "$(TOPDIR)/include/scan.mk" \
			TOPDIR="$(TOPDIR)" \
			NATIVE_BUILD=1 \
			NATIVE_WORK_DIR="$(NATIVE_WORK_DIR)" \
			NATIVE_CONFIG="$(NATIVE_CONFIG_FILE)" \
			TMP_DIR="$(NATIVE_TMP_DIR)" \
			SCAN_TARGET="packageinfo" \
			SCAN_DIR="package" \
			SCAN_NAME="package" \
			SCAN_COOKIE=native \
			SCAN_DEPTH=5 \
			SCAN_EXTRA="" \
			SCAN_MAKEOPTS="NATIVE_BUILD=1 NATIVE_WORK_DIR=$(NATIVE_WORK_DIR) NATIVE_CONFIG=$(NATIVE_CONFIG_FILE)" && \
		touch "$(NATIVE_SCAN_STAMP)"; \
	fi
endef

define native_scan_targetinfo
	@if [ ! -f "$(NATIVE_TARGET_SCAN_STAMP)" ] || [ ! -f "$(NATIVE_TMP_DIR)/.targetinfo" ] || \
	    [ -n "$$(find -L target/linux -maxdepth 3 \( -type d -o -name Makefile -o -name '*.mk' -o -name 'config-*' -o -name 'kernel-*' \) -newer "$(NATIVE_TARGET_SCAN_STAMP)" -print -quit 2>/dev/null)" ] || \
	    [ -n "$$(find include rules.mk -maxdepth 1 -name '*.mk' -newer "$(NATIVE_TARGET_SCAN_STAMP)" -print -quit 2>/dev/null)" ]; then \
		$(call native_refresh_scan_list,targetinfo) && \
		$(MAKE) -j1 -r -s -f "$(TOPDIR)/include/scan.mk" \
			TOPDIR="$(TOPDIR)" \
			NATIVE_BUILD=1 \
			NATIVE_WORK_DIR="$(NATIVE_WORK_DIR)" \
			NATIVE_CONFIG="$(NATIVE_CONFIG_FILE)" \
			TMP_DIR="$(NATIVE_TMP_DIR)" \
			SCAN_TARGET="targetinfo" \
			SCAN_DIR="target/linux" \
			SCAN_NAME="target" \
			SCAN_COOKIE=native \
			SCAN_DEPTH=3 \
			SCAN_EXTRA="" \
			SCAN_MAKEOPTS="TARGET_BUILD=1 NATIVE_BUILD=1 NATIVE_WORK_DIR=$(NATIVE_WORK_DIR) NATIVE_CONFIG=$(NATIVE_CONFIG_FILE)" && \
		touch "$(NATIVE_TARGET_SCAN_STAMP)"; \
	fi
endef

define native_gen_kconfig_meta
	@set -e; for pair in "package:.packageinfo:.config-package.in" "target:.targetinfo:.config-target.in"; do \
		type=$${pair%%:*}; rest=$${pair#*:}; info=$${rest%%:*}; out=$${rest#*:}; \
		f="$(NATIVE_TMP_DIR)/$$info"; t="$(NATIVE_TMP_DIR)/$$out"; \
		if [ ! -f "$$t" ] || [ "$$f" -nt "$$t" ] || \
		   [ "$(TOPDIR)/scripts/$${type}-metadata.pl" -nt "$$t" ] || \
		   [ "$(TOPDIR)/scripts/metadata.pm" -nt "$$t" ]; then \
			tmp=$$(mktemp "$$t.XXXXXX") && \
			trap 'rm -f "$$tmp"' EXIT && \
			"$(TOPDIR)/scripts/$${type}-metadata.pl" config "$$f" > "$$tmp" && \
			mv "$$tmp" "$$t"; \
		fi; \
	done
	@tmp=$$(mktemp "$(NATIVE_TMP_DIR)/.config-feeds.in.XXXXXX"); \
	trap 'rm -f "$$tmp"' EXIT; \
	"$(TOPDIR)/scripts/feeds" feed_config > "$$tmp" && \
	if [ -f "$(NATIVE_TMP_DIR)/.config-feeds.in" ] && cmp -s "$$tmp" "$(NATIVE_TMP_DIR)/.config-feeds.in"; then \
		rm -f "$$tmp"; \
	else \
		mv "$$tmp" "$(NATIVE_TMP_DIR)/.config-feeds.in"; \
	fi
endef

define native_gen_packagedeps
	@tmp=$$(mktemp "$(NATIVE_PACKAGEDEPS_KEY).XXXXXX"); \
	trap 'rm -f "$$tmp"' EXIT; \
	{ \
		printf 'config=%s\n' "$(NATIVE_CONFIG_FILE)"; \
		if [ -f "$(NATIVE_CONFIG_FILE)" ]; then sha256sum "$(NATIVE_CONFIG_FILE)"; fi; \
		printf 'requested=%s\n' "$(NATIVE_REQUESTED_PACKAGES)"; \
		printf 'cpp_cache=%s\n' "$(native_cpp_cache)"; \
		printf 'kernel_manifest=%s\n' "$(NATIVE_KERNEL_MANIFEST)"; \
		if [ -f "$(NATIVE_M2_MANIFEST)" ]; then sha256sum "$(NATIVE_M2_MANIFEST)"; fi; \
		if [ -f "$(NATIVE_KERNEL_MANIFEST)" ]; then sha256sum "$(NATIVE_KERNEL_MANIFEST)"; fi; \
		printf 'root_manifest=%s\n' "$(NATIVE_ROOT_MANIFEST)"; \
		if [ -f "$(NATIVE_ROOT_MANIFEST)" ]; then sha256sum "$(NATIVE_ROOT_MANIFEST)"; fi; \
		if [ -f "$(NATIVE_WORK_DIR)/.repo-metadata.json" ]; then sha256sum "$(NATIVE_WORK_DIR)/.repo-metadata.json"; fi; \
	} > "$$tmp"; \
	if [ ! -f "$(NATIVE_PACKAGEDEPS_KEY)" ] || ! cmp -s "$$tmp" "$(NATIVE_PACKAGEDEPS_KEY)"; then \
		mv "$$tmp" "$(NATIVE_PACKAGEDEPS_KEY)"; \
	else \
		rm -f "$$tmp"; \
	fi
	@set -e; out="$(NATIVE_TMP_DIR)/.packagedeps"; \
	if [ ! -f "$$out" ] || [ "$(NATIVE_TMP_DIR)/.packageinfo" -nt "$$out" ] || \
	   [ "$(NATIVE_PACKAGEDEPS_KEY)" -nt "$$out" ] || \
	   [ "$(TOPDIR)/scripts/package-metadata.pl" -nt "$$out" ] || \
	   [ "$(TOPDIR)/scripts/metadata.pm" -nt "$$out" ]; then \
		tmp=$$(mktemp "$$out.XXXXXX"); \
		trap 'rm -f "$$tmp" "$$tmp.log"' EXIT; \
		set -- --selective --config "$(NATIVE_CONFIG_FILE)"; \
		if [ -n "$(NATIVE_REQUESTED_PACKAGES)" ]; then \
			set -- "$$@" --extra-packages "$(NATIVE_REQUESTED_PACKAGES)"; \
		fi; \
		if [ -f "$(NATIVE_M2_MANIFEST)" ]; then \
			set -- "$$@" --m2-manifest "$(NATIVE_M2_MANIFEST)"; \
		fi; \
		if [ -f "$(NATIVE_WORK_DIR)/.repo-metadata.json" ]; then \
			set -- "$$@" --repo-metadata "$(NATIVE_WORK_DIR)/.repo-metadata.json"; \
		fi; \
		if [ -f "$(NATIVE_KERNEL_MANIFEST)" ]; then \
			set -- "$$@" --kernel-manifest "$(NATIVE_KERNEL_MANIFEST)"; \
		fi; \
		if [ -f "$(NATIVE_ROOT_MANIFEST)" ]; then \
			set -- "$$@" --root-manifest "$(NATIVE_ROOT_MANIFEST)"; \
		fi; \
		"$(TOPDIR)/scripts/package-metadata.pl" "$$@" mk "$(NATIVE_TMP_DIR)/.packageinfo" > "$$tmp" 2> "$$tmp.log" || { \
			rc=$$?; cat "$$tmp.log" >&2; exit "$$rc"; \
		}; \
		if [ "$(native_cpp_cache)" = 1 ] && grep -q '^package-[ym] += feeds/packages/rust$$' "$$tmp" && \
		   grep -q '^package- += custom/sccache$$' "$$tmp"; then \
			"$(TOPDIR)/scripts/package-metadata.pl" "$$@" --extra-packages "$(NATIVE_REQUESTED_PACKAGES) sccache" \
				mk "$(NATIVE_TMP_DIR)/.packageinfo" > "$$tmp" 2> "$$tmp.log" || { \
				rc=$$?; cat "$$tmp.log" >&2; exit "$$rc"; \
			}; \
		fi; \
		mv "$$tmp.log" "$$out.log"; \
		mv "$$tmp" "$$out"; \
		if [ -s "$$out.log" ]; then \
			$(if $(strip $(OPENWRT_VERBOSE)),cat "$$out.log" >&2,printf 'Package dependency diagnostics: %s lines in %s\n' "$$(wc -l < "$$out.log")" "$$out.log" >&2); \
		fi; \
	fi
	@out="$(NATIVE_TMP_DIR)/.packageauxvars"; \
	if [ ! -f "$$out" ] || [ "$(NATIVE_TMP_DIR)/.packageinfo" -nt "$$out" ] || \
	   [ "$(TOPDIR)/scripts/package-metadata.pl" -nt "$$out" ] || \
	   [ "$(TOPDIR)/scripts/metadata.pm" -nt "$$out" ]; then \
		tmp=$$(mktemp "$$out.XXXXXX") && \
		trap 'rm -f "$$tmp"' EXIT && \
		"$(TOPDIR)/scripts/package-metadata.pl" pkgaux "$(NATIVE_TMP_DIR)/.packageinfo" > "$$tmp" && \
		mv "$$tmp" "$$out"; \
	fi
endef

native-prep-kconfig: FORCE
	$(native_sync_scan_config_key)
	$(native_scan_packageinfo)
	$(native_scan_targetinfo)
	$(native_gen_kconfig_meta)

.PHONY: native-prep-maintenance
native-prep-maintenance: native-prep-kconfig
	$(native_gen_packagedeps)

native-config: native-prep-kconfig
	$(call native_build_kconfig_tool,conf)
	@mkdir -p "$$(dirname "$(NATIVE_CONFIG_FILE)")"
	@[ -L "$(NATIVE_CONFIG_FILE)" ] && export KCONFIG_OVERWRITECONFIG=1 || true; \
		KCONFIG_CONFIG="$(NATIVE_CONFIG_FILE)" OPENWRT_KCONFIG_TMP_DIR="$(NATIVE_TMP_DIR)" \
		"$(TOPDIR)/scripts/config/conf" $(KCONF_FLAGS) "$(TOPDIR)/Config.in"
	$(native_sync_scan_config_key)
	$(native_scan_packageinfo)
	$(native_scan_targetinfo)
	$(native_gen_kconfig_meta)

native-defconfig: native-prep-kconfig
	$(call native_build_kconfig_tool,conf)
	@mkdir -p "$$(dirname "$(NATIVE_CONFIG_FILE)")"
	@touch "$(NATIVE_CONFIG_FILE)"
	@if [ ! -s "$(NATIVE_CONFIG_FILE)" ] && [ -e "$(HOME)/.openwrt/defconfig" ]; then \
		cp "$(HOME)/.openwrt/defconfig" "$(NATIVE_CONFIG_FILE)"; \
	fi
	@[ -L "$(NATIVE_CONFIG_FILE)" ] && export KCONFIG_OVERWRITECONFIG=1 || true; \
		KCONFIG_CONFIG="$(NATIVE_CONFIG_FILE)" OPENWRT_KCONFIG_TMP_DIR="$(NATIVE_TMP_DIR)" \
		"$(TOPDIR)/scripts/config/conf" $(KCONF_FLAGS) --defconfig="$(NATIVE_CONFIG_FILE)" "$(TOPDIR)/Config.in"
	$(native_sync_scan_config_key)
	$(native_scan_packageinfo)
	$(native_scan_targetinfo)
	$(native_gen_kconfig_meta)

native-oldconfig: native-prep-kconfig
	$(call native_build_kconfig_tool,conf)
	@mkdir -p "$$(dirname "$(NATIVE_CONFIG_FILE)")"
	@[ -L "$(NATIVE_CONFIG_FILE)" ] && export KCONFIG_OVERWRITECONFIG=1 || true; \
		KCONFIG_CONFIG="$(NATIVE_CONFIG_FILE)" OPENWRT_KCONFIG_TMP_DIR="$(NATIVE_TMP_DIR)" \
		"$(TOPDIR)/scripts/config/conf" $(KCONF_FLAGS) --$(if $(confdefault),$(confdefault),old)config "$(TOPDIR)/Config.in"
	$(native_sync_scan_config_key)
	$(native_scan_packageinfo)
	$(native_scan_targetinfo)
	$(native_gen_kconfig_meta)

native-menuconfig: native-prep-kconfig
	$(call native_build_kconfig_tool,mconf)
	@mkdir -p "$$(dirname "$(NATIVE_CONFIG_FILE)")"
	@if [ ! -e "$(NATIVE_CONFIG_FILE)" ] && [ -e "$(HOME)/.openwrt/defconfig" ]; then \
		cp "$(HOME)/.openwrt/defconfig" "$(NATIVE_CONFIG_FILE)"; \
	fi
	@[ -L "$(NATIVE_CONFIG_FILE)" ] && export KCONFIG_OVERWRITECONFIG=1 || true; \
		KCONFIG_CONFIG="$(NATIVE_CONFIG_FILE)" OPENWRT_KCONFIG_TMP_DIR="$(NATIVE_TMP_DIR)" \
		"$(TOPDIR)/scripts/config/mconf" "$(TOPDIR)/Config.in"
	$(native_sync_scan_config_key)
	$(native_scan_packageinfo)
	$(native_scan_targetinfo)
	$(native_gen_kconfig_meta)

native-nconfig: native-prep-kconfig
	$(call native_build_kconfig_tool,nconf)
	@mkdir -p "$$(dirname "$(NATIVE_CONFIG_FILE)")"
	@if [ ! -e "$(NATIVE_CONFIG_FILE)" ] && [ -e "$(HOME)/.openwrt/defconfig" ]; then \
		cp "$(HOME)/.openwrt/defconfig" "$(NATIVE_CONFIG_FILE)"; \
	fi
	@[ -L "$(NATIVE_CONFIG_FILE)" ] && export KCONFIG_OVERWRITECONFIG=1 || true; \
		KCONFIG_CONFIG="$(NATIVE_CONFIG_FILE)" OPENWRT_KCONFIG_TMP_DIR="$(NATIVE_TMP_DIR)" \
		"$(TOPDIR)/scripts/config/nconf" "$(TOPDIR)/Config.in"
	$(native_sync_scan_config_key)
	$(native_scan_packageinfo)
	$(native_scan_targetinfo)
	$(native_gen_kconfig_meta)

# Configure once without modifying the caller's .config. Both Make passes and
# the kernel, userspace and image builders consume this normalized copy.
native-effective-config: native-prep-kconfig
	$(call native_build_kconfig_tool,conf)
	@set -e; test -r "$(NATIVE_CONFIG_FILE)" || { echo "Missing configuration file: $(NATIVE_CONFIG_FILE) (run make defconfig or menuconfig)" >&2; exit 1; }; \
	out="$(NATIVE_TMP_DIR)/.effective.config"; tmp=$$(mktemp "$$out.XXXXXX"); \
	trap 'rm -f "$$tmp" "$$tmp.old"' EXIT; \
	KCONFIG_CONFIG="$$tmp" OPENWRT_KCONFIG_TMP_DIR="$(NATIVE_TMP_DIR)" \
		"$(TOPDIR)/scripts/config/conf" -s $(KCONF_FLAGS) --defconfig="$(NATIVE_CONFIG_FILE)" "$(TOPDIR)/Config.in"; \
	python3 "$(TOPDIR)/scripts/native-kernel-profile.py" "$$tmp" "$(NATIVE_KERNEL_MANIFEST)"; \
	if ! cmp -s "$$out" "$$tmp"; then mv "$$tmp" "$$out"; fi

native-prep-world: NATIVE_WORLD_PREP=1
.PHONY: native-prep-kernel native-prep-bootstrap
native-prep-bootstrap: native-effective-config
	@if [ "$(NATIVE_WORLD_PREP):$(NATIVE_ALLOW_M2_EXPERIMENTAL)" = "1:1" ]; then \
		echo "ERROR: M2 experiments require an isolated single-package target" >&2; exit 1; \
	fi
	@if [ "$(NATIVE_ALLOW_M2_EXPERIMENTAL)" != "1" ]; then \
		python3 "$(TOPDIR)/scripts/native-bootstrap.py" --repo "$(TOPDIR)" \
			--config "$(NATIVE_TMP_DIR)/.effective.config" --work-dir "$(NATIVE_WORK_DIR)" \
			--packageinfo "$(NATIVE_TMP_DIR)/.packageinfo" --host-dir "$(NATIVE_HOST_ROOT)" \
			--m2-dir "$(NATIVE_M2_DIR)" --root-dir "$(NATIVE_ROOT_DIR)" \
			--root-manifest "$(NATIVE_ROOT_MANIFEST)" --repo-dir "$(NATIVE_REPO_DIR)" \
			--jobs "$(or $(NATIVE_JOBS),$(shell nproc))" \
			$(if $(NATIVE_SEED_DIR),--seed-dir "$(NATIVE_SEED_DIR)"); \
	fi

.PHONY: native-prep-kernel-tools
native-prep-kernel-tools: KERNEL_TOOLS_OPTION=--prepare-tools-only
native-prep-kernel native-prep-kernel-tools: native-prep-bootstrap
	@python3 "$(TOPDIR)/scripts/native-kernel-track.py" \
		--repo "$(TOPDIR)" --output-dir "$(NATIVE_KERNEL_DIR)" --manifest "$(NATIVE_KERNEL_MANIFEST)" \
		--config "$(NATIVE_TMP_DIR)/.effective.config" --packageinfo "$(NATIVE_TMP_DIR)/.packageinfo" \
		$(KERNEL_TOOLS_OPTION) --sync-repo "$(NATIVE_REPO_DIR)" --root-dir "$(NATIVE_ROOT_DIR)" \
		--root-manifest "$(NATIVE_ROOT_MANIFEST)" --m2-dir "$(NATIVE_M2_DIR)" \
		$(if $(NATIVE_JOBS),-j "$(NATIVE_JOBS)")

native-prep-world: native-prep-kernel
native-prep: native-prep-bootstrap
native-prep native-prep-world:
	@set -- prepare-workspace --repo "$(TOPDIR)" --m2-dir "$(NATIVE_M2_DIR)" \
		--root-dir "$(NATIVE_ROOT_DIR)" --root-manifest "$(NATIVE_ROOT_MANIFEST)" \
		--repo-dir "$(NATIVE_REPO_DIR)" --work-dir "$(NATIVE_WORK_DIR)"; \
	if [ "$(NATIVE_ALLOW_M2_EXPERIMENTAL)" = "1" ]; then set -- "$$@" --m2-experimental; fi; \
	if [ -f "$(NATIVE_KERNEL_MANIFEST)" ]; then set -- "$$@" --kernel-manifest "$(NATIVE_KERNEL_MANIFEST)"; fi; \
	python3 "$(TOPDIR)/scripts/native-root.py" "$$@"
	$(native_gen_packagedeps)
	@if [ "$(NATIVE_ALLOW_M2_EXPERIMENTAL)" != "1" ] && grep -q '^NATIVE_TOOLCHAIN_PACKAGES :=' "$(NATIVE_TMP_DIR)/.packagedeps"; then \
		python3 "$(TOPDIR)/scripts/native-root.py" prepare-toolchain-packages --repo "$(TOPDIR)" \
			--m2-dir "$(NATIVE_M2_DIR)" --repo-dir "$(NATIVE_REPO_DIR)" --work-dir "$(NATIVE_WORK_DIR)"; \
	fi

native-prep native-prep-world: private NATIVE_CONFIG_FILE = $(NATIVE_TMP_DIR)/.effective.config
native-effective-config: private NATIVE_CONFIG_FILE = $(if $(NATIVE_CONFIG),$(abspath $(NATIVE_CONFIG)),$(TOPDIR)/.config)
