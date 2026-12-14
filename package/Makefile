#
# Copyright (C) 2006-2010 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

curdir:=package

include $(INCLUDE_DIR)/feeds.mk
include $(INCLUDE_DIR)/rootfs.mk

PACKAGE_DEPS_FILE ?= $(TMP_DIR)/.packagedeps
-include $(PACKAGE_DEPS_FILE)
package-y += kernel/linux
$(curdir)/autoremove:=1
$(curdir)/builddirs:=$(if $(NATIVE_KERNEL_PHASE),$(NATIVE_KERNEL_RECIPES),$(sort $(package-) $(package-y) $(package-m)))
$(curdir)/builddirs-default:=. $(sort $(package-y) $(package-m))
$(curdir)/builddirs-prereq:=. $(sort $(prereq-y) $(prereq-m))
ifdef CHECK_ALL
$(curdir)/builddirs-check:=$($(curdir)/builddirs)
$(curdir)/builddirs-download:=$($(curdir)/builddirs)
endif
ifneq ($(IGNORE_ERRORS),)
  package-y-filter := $(package-y)
  package-m-filter := $(filter-out $(package-y),$(package-m))
  package-n-filter := $(filter-out $(package-y) $(package-m),$(package-))
  package-ignore-errors := $(filter n m y,$(IGNORE_ERRORS))
  package-ignore-errors := $(if $(package-ignore-errors),$(package-ignore-errors),n m)
  package-ignore-subdirs := $(sort $(foreach m,$(package-ignore-errors),$(package-$(m)-filter)))
  $(curdir)/builddirs-ignore-download := $(package-ignore-subdirs)
  $(curdir)/builddirs-ignore-compile := $(package-ignore-subdirs)
  $(curdir)/builddirs-ignore-host-download := $(package-ignore-subdirs)
  $(curdir)/builddirs-ignore-host-compile := $(package-ignore-subdirs)
endif

PACKAGE_INSTALL_FILES:= \
	$(foreach pkg,$(sort $(package-y)), \
		$(foreach variant, \
			$(if $(strip $(package/$(pkg)/variants)), \
				$(package/$(pkg)/variants), \
				$(if $(package/$(pkg)/default-variant), \
					$(package/$(pkg)/default-variant), \
					default \
				) \
			), \
			$(PKG_INFO_DIR)/$(lastword $(subst /,$(space),$(pkg))).$(variant).install \
		) \
	)

$(curdir)/cleanup: $(TMP_DIR)/.build
	rm -rf $(STAGING_DIR_ROOT)

PACKAGE_EXT:=$(if $(CONFIG_USE_APK),apk,ipk)
PACKAGE_INDEX_FILE:=$(PACKAGE_DIR_ALL)/$(if $(CONFIG_USE_APK),packages.adb,Packages)
PACKAGE_MERGE_LIST:=$(PACKAGE_DIR_ALL).list

KERNEL_REUSE_OVERRIDE_DIRS:=$(if $(KERNEL_REUSE_DIR),$(KERNEL_REUSE_DIR)/kernel $(wildcard $(KERNEL_REUSE_DIR)/kmods/*))

define package_merge_links
	python3 $(SCRIPT_DIR)/apk-index.py merge --dest "$(PACKAGE_DIR_ALL)" --ext "$(PACKAGE_EXT)" $(foreach d,$(KERNEL_REUSE_OVERRIDE_DIRS),--override-dir "$(d)") $(PACKAGE_SUBDIRS);
endef

# Kernel packages are assembled from every packed kmod, so they must be built
# after all package compiles and before the package lists are merged.
$(curdir)/kernel-bundle: FORCE
ifeq ($(CONFIG_OPENWRT_KERNEL_UPGRADE),y)
	+$(SUBMAKE) -r -C $(TOPDIR)/package/kernel/linux kernel-bundle
endif

$(curdir)/merge: $(curdir)/kernel-bundle
	mkdir -p $(dir $(PACKAGE_MERGE_LIST))
	find $(KERNEL_REUSE_OVERRIDE_DIRS) $(PACKAGE_SUBDIRS) -maxdepth 1 -name '*.$(PACKAGE_EXT)' \
		-printf '%p %s %T@\n' 2>/dev/null | LC_ALL=C sort > $(PACKAGE_MERGE_LIST).new
	if cmp -s $(PACKAGE_MERGE_LIST).new $(PACKAGE_MERGE_LIST) && \
	   [ -f $(PACKAGE_INDEX_FILE) ]; then \
		rm -f $(PACKAGE_MERGE_LIST).new; \
	else \
		$(package_merge_links) \
		mv $(PACKAGE_MERGE_LIST).new $(PACKAGE_MERGE_LIST); \
	fi

$(BUILD_KEY_APK_SEC):
	$(STAGING_DIR_HOST)/bin/openssl ecparam -name prime256v1 -genkey -noout -out $(BUILD_KEY_APK_SEC)

$(BUILD_KEY_APK_PUB): $(BUILD_KEY_APK_SEC)
	$(STAGING_DIR_HOST)/bin/openssl ec -in $(BUILD_KEY_APK_SEC) -pubout > $(BUILD_KEY_APK_PUB)

$(curdir)/merge-index: $(curdir)/merge
ifneq ($(CONFIG_USE_APK),)
	python3 $(SCRIPT_DIR)/apk-index.py index \
		--dir "$(PACKAGE_DIR_ALL)" \
		--apk "$(STAGING_DIR_HOST)/bin/apk" \
		--root "$(TOPDIR)" \
		--keys-dir "$(TOPDIR)" \
		$(if $(CONFIG_SIGNED_PACKAGES),--sign "$(BUILD_KEY_APK_SEC)")
else
	[ -f $(PACKAGE_INDEX_FILE) ] || \
	(cd $(PACKAGE_DIR_ALL) && $(SCRIPT_DIR)/ipkg-make-index.sh . 2>&1 > Packages; )
endif

ifndef SDK
  $(curdir)//compile = $(STAGING_DIR)/.prepared $(BIN_DIR)
ifneq ($(CONFIG_USE_APK),)
  $(curdir)//compile += $(if $(and $(filter 1,$(USE_PREBUILT_HOST_APK)),$(wildcard $(STAGING_DIR_HOST)/bin/apk)),,$(curdir)/system/apk/host/compile) $(BUILD_KEY_APK_SEC) $(BUILD_KEY_APK_PUB)
else
  $(curdir)/compile: $(curdir)/system/opkg/host/compile
endif
else
ifneq ($(CONFIG_USE_APK),)
  $(curdir)//compile += $(BUILD_KEY_APK_SEC) $(BUILD_KEY_APK_PUB)
endif
endif

# The rootfs is a function of the package index, which holds a hash of every
# package, and of the inputs below. Installing it takes a few seconds, so
# keep a copy and restore it if none of them changed. Later build steps
# modify the rootfs, so it is always restored from the copy.
ROOTFS_CACHE:=$(TARGET_ROOTFS_DIR)/rootfs-cache-$(BOARD)$(if $(CONFIG_OPENWRT_SYSTEMD),-systemd)

define rootfs_cache_key
$(shell python3 $(SCRIPT_DIR)/rootfs-cache-key.py \
	--install-args '$(subst ','\'',$(1))' \
	--epoch '$(SOURCE_DATE_EPOCH)' \
	--input-file '$(PACKAGE_DIR_ALL)/packages.adb' \
	--input-file '$(DOTCONFIG)' \
	--input-file '$(STAGING_DIR_HOST)/bin/apk' \
	--input-file '$(STAGING_DIR_HOST)/bin/tar' \
	--input-file '$(STAGING_DIR_HOST)/bin/libdeflate-gzip' \
	$(if $(CONFIG_SIGNED_PACKAGES),--input-file '$(BUILD_KEY_APK_PUB)') \
	$(if $(CONFIG_OPENWRT_SYSTEMD),--input-file '$(SCRIPT_DIR)/merge-usr.py') \
	--input-file '$(INCLUDE_DIR)/rootfs.mk' \
	--input-file '$(TOPDIR)/package/Makefile' \
	--overlay-dir '$(TOPDIR)/files')
endef

define rootfs_cache_restore
	cp -a $(ROOTFS_CACHE)/root $(TARGET_DIR)
	cp -a $(ROOTFS_CACHE)/root.orig $(TARGET_DIR_ORIG)
endef

KERNEL_PIN_VERSION = $(strip $(shell cat $(if $(KERNEL_REUSE_DIR),$(KERNEL_REUSE_DIR)/kernel-package.version,$(STAGING_DIR)/kernel-package.version) 2>/dev/null))
KERNEL_ABI_FILE = $(if $(KERNEL_REUSE_DIR),$(KERNEL_REUSE_DIR)/kernel.version,$(STAGING_DIR)/kernel.version)
APK_INSTALL_ARGS = \
	$(if $(CONFIG_OPENWRT_KERNEL_UPGRADE),linux-image-openwrt$(if $(KERNEL_PIN_VERSION),=$(KERNEL_PIN_VERSION))) \
	$(foreach pkg,$(shell cat $(TMP_DIR)/apk_install_pkgs 2>/dev/null),$(pkg)$(call GetABISuffix,$(pkg))) \
	base-files=$(shell cat $(STAGING_DIR)/base-files.version) \
	libc=$(shell cat $(STAGING_DIR)/libc.version) \
	kernel=$(subst -rc,_rc,$(shell cat $(KERNEL_ABI_FILE)))

define apk_install_rootfs
	mkdir -p $(TARGET_DIR)/tmp
	$(call apk,$(TARGET_DIR)) add --no-cache --initdb --no-scripts --arch $(ARCH_PACKAGES) \
		--repositories-file /dev/null --repository file://$(PACKAGE_DIR_ALL)/packages.adb \
		$(if $(CONFIG_SIGNED_PACKAGES),,--allow-untrusted) \
		$$(cat $(TMP_DIR)/apk_install_list)
	$(if $(and $(CONFIG_OPENWRT_KERNEL_UPGRADE),$(KERNEL_PIN_VERSION)), \
		sed -i 's/^linux-image-openwrt=.*$$/linux-image-openwrt/' $(TARGET_DIR)/etc/apk/world)
	$(if $(CONFIG_OPENWRT_KERNEL_UPGRADE), \
		sed -i 's/^libc=.*$$/libc/' $(TARGET_DIR)/etc/apk/world)
	$(if $(CONFIG_OPENWRT_SYSTEMD),find $(TARGET_DIR)/run -mindepth 1 ! -name .keep -delete,rm -rf $(TARGET_DIR)/run)
	$(CP) $(TARGET_DIR) $(TARGET_DIR_ORIG)
	$(call prepare_rootfs,$(TARGET_DIR),$(TOPDIR)/files)
	$(if $(CONFIG_USE_MKLIBS),, \
		rm -rf $(ROOTFS_CACHE).new; \
		mkdir -p $(ROOTFS_CACHE).new; \
		cp -a $(TARGET_DIR) $(ROOTFS_CACHE).new/root; \
		cp -a $(TARGET_DIR_ORIG) $(ROOTFS_CACHE).new/root.orig; \
		echo $(ROOTFS_KEY) > $(ROOTFS_CACHE).new/key; \
		rm -rf $(ROOTFS_CACHE); \
		mv $(ROOTFS_CACHE).new $(ROOTFS_CACHE))
endef

$(curdir)/verify-install-set: $(TMP_DIR)/.build $(curdir)/merge $(curdir)/merge-index
ifneq ($(CONFIG_USE_APK),)
	python3 $(SCRIPT_DIR)/verify-install-set.py --packageinfo $(TMP_DIR)/.packageinfo --config $(DOTCONFIG) --output-pkgs $(TMP_DIR)/apk_install_pkgs --install-files $(PACKAGE_INSTALL_FILES)
endif

$(curdir)/install: $(curdir)/verify-install-set
	- find $(STAGING_DIR_ROOT) -type d | $(XARGS) chmod 0755
	rm -rf $(TARGET_DIR) $(TARGET_DIR_ORIG)
ifneq ($(CONFIG_USE_APK),)
	$(eval ROOTFS_KEY:=$(call rootfs_cache_key,$(APK_INSTALL_ARGS)))
	$(file >$(TMP_DIR)/apk_install_list,$(APK_INSTALL_ARGS))
	$(if $(and $(if $(CONFIG_USE_MKLIBS),,1),$(wildcard $(ROOTFS_CACHE)/root),$(wildcard $(ROOTFS_CACHE)/root.orig),$(filter $(ROOTFS_KEY),$(shell cat $(ROOTFS_CACHE)/key 2>/dev/null))),$(rootfs_cache_restore),$(apk_install_rootfs))
else
	mkdir -p $(TARGET_DIR)/tmp
	$(file >$(TMP_DIR)/opkg_install_list,\
	  $(call opkg_package_files,\
	    $(foreach pkg,$(shell cat $(PACKAGE_INSTALL_FILES) 2>/dev/null),$(pkg)$(call GetABISuffix,$(pkg)))))
	$(call opkg,$(TARGET_DIR)) install $$(cat $(TMP_DIR)/opkg_install_list)
	@for file in $(PACKAGE_INSTALL_FILES); do \
		[ -s $$file.flags ] || continue; \
		for flag in `cat $$file.flags`; do \
			$(call opkg,$(TARGET_DIR)) flag $$flag `cat $$file`; \
		done; \
	done || true
	$(CP) $(TARGET_DIR) $(TARGET_DIR_ORIG)
	$(call prepare_rootfs,$(TARGET_DIR),$(TOPDIR)/files)
endif

$(curdir)/index: FORCE
	@echo Generating package index...
ifneq ($(CONFIG_USE_APK),)
	@set -e; for d in $(PACKAGE_SUBDIRS); do \
		python3 $(SCRIPT_DIR)/apk-index.py index \
			--dir "$$d" \
			--apk "$(STAGING_DIR_HOST)/bin/apk" \
			--root "$(TOPDIR)" \
			--keys-dir "$(TOPDIR)" \
			$(if $(CONFIG_SIGNED_PACKAGES),--sign "$(BUILD_KEY_APK_SEC)") \
			--make-index-json "$(SCRIPT_DIR)/make-index-json.py" \
			--arch "$(ARCH_PACKAGES)"; \
	done
ifdef CONFIG_JSON_CYCLONEDX_SBOM
	@echo Creating CycloneDX package SBOMs...
	@for d in $(PACKAGE_SUBDIRS); do \
		[ -d $$d ] && \
			cd $$d || continue; \
		[ -f packages.adb ] || continue; \
		$(STAGING_DIR_HOST)/bin/apk adbdump --format json packages.adb | \
			$(SCRIPT_DIR)/make-sbom.py - -f apk > Packages.bom.cdx.json || true; \
	done
endif
else
	@for d in $(PACKAGE_SUBDIRS); do ( \
		mkdir -p $$d; \
		cd $$d || continue; \
		$(SCRIPT_DIR)/ipkg-make-index.sh . 2>&1 > Packages.manifest; \
		grep -vE '^(Maintainer|LicenseFiles|Source|SourceName|Require|SourceDateEpoch)' Packages.manifest > Packages; \
		case "$$(((64 + $$(stat -L -c%s Packages)) % 128))" in 110|111) \
			$(call ERROR_MESSAGE,WARNING: Applying padding in $$d/Packages to workaround usign SHA-512 bug!); \
			{ echo ""; echo ""; } >> Packages;; \
		esac; \
		$(SCRIPT_DIR)/make-index-json.py -f opkg -a "$(ARCH_PACKAGES)" Packages > index.json; \
		$(STAGING_DIR_HOST)/bin/libdeflate-gzip -12 -n -c Packages > Packages.gz; \
	); done
ifdef CONFIG_SIGNED_PACKAGES
	@echo Signing package index...
	@for d in $(PACKAGE_SUBDIRS); do ( \
		[ -d $$d ] && \
			cd $$d || continue; \
		$(STAGING_DIR_HOST)/bin/usign -S -m Packages -s $(BUILD_KEY); \
	); done
endif
ifdef CONFIG_JSON_CYCLONEDX_SBOM
	@echo Creating CycloneDX package SBOMs...
	@for d in $(PACKAGE_SUBDIRS); do ( \
		[ -d $$d ] && \
			cd $$d || continue; \
		$(SCRIPT_DIR)/package-metadata.pl pkgcyclonedxsbom Packages.manifest > Packages.bom.cdx.json || true; \
	); done
endif
endif
	$(call sha256sums,$(OUTPUT_DIR)/packages/$(ARCH_PACKAGES),1)

$(curdir)/flags-install:= -j1

$(TMP_DIR)/.config-packages: $(DOTCONFIG) $(if $(wildcard $(TMP_DIR)/.config-packages),,FORCE)
	@mkdir -p $(@D)
	@sig=$$(stat -c '%y %s' "$(DOTCONFIG)" 2>/dev/null); \
	if [ -f "$@" ] && [ -n "$$sig" ] && [ -f "$@.sig" ] && [ "$$(cat "$@.sig" 2>/dev/null)" = "$$sig" ]; then \
		exit 0; \
	fi; \
	tmp=$$(mktemp "$@.XXXXXX"); \
	grep -v '^CONFIG_OPENWRT_KERNEL_SEQUENCE=' "$(DOTCONFIG)" > "$$tmp" || true; \
	if [ ! -f "$@" ] || ! cmp -s "$$tmp" "$@"; then \
		mv "$$tmp" "$@"; \
	else \
		rm -f "$$tmp"; \
	fi; \
	if [ -n "$$sig" ]; then \
		stmp=$$(mktemp "$@.sig.XXXXXX"); \
		printf '%s\n' "$$sig" > "$$stmp" && mv "$$stmp" "$@.sig"; \
	fi

$(eval $(call stampfile,$(curdir),package,prereq,.config))
$(eval $(call stampfile,$(curdir),package,cleanup,$(TMP_DIR)/.config-packages $(TMP_DIR)/.packageinfo))
$(eval $(call stampfile,$(curdir),package,compile,$(TMP_DIR)/.build))
$(eval $(call stampfile,$(curdir),package,install,$(TMP_DIR)/.build))
$(eval $(call stampfile,$(curdir),package,check,$(TMP_DIR)/.build))

$(eval $(call subdir,$(curdir)))
