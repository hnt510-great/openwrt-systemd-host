# SPDX-License-Identifier: GPL-2.0-only
#
# Copyright (C) 2006-2020 OpenWrt.org

__package_mk:=1

all: $(if $(DUMP),dumpinfo,$(if $(CHECK),check,compile))

include $(INCLUDE_DIR)/download.mk

PKG_BUILD_DIR ?= $(BUILD_DIR)/$(if $(BUILD_VARIANT),$(PKG_NAME)-$(BUILD_VARIANT)/)$(PKG_NAME)$(if $(PKG_VERSION),-$(PKG_VERSION))
PKG_INSTALL_DIR ?= $(PKG_BUILD_DIR)/ipkg-install
PKG_BUILD_PARALLEL ?=
PKG_SKIP_DOWNLOAD=$(USE_SOURCE_DIR)$(USE_GIT_TREE)$(USE_GIT_SRC_CHECKOUT)

MAKE_J:=$(if $(MAKE_JOBSERVER),$(MAKE_JOBSERVER) $(if $(filter 3.% 4.0 4.1,$(MAKE_VERSION)),-j))

# Make expands PKG_SOURCE_DATE_EPOCH for every recipe of the package, so
# keep the result for each directory.
source_date_epoch=$(if $(filter undefined,$(origin source_date_epoch/$(1))),$(eval source_date_epoch/$(1):=$(shell $(TOPDIR)/scripts/get_source_date_epoch.sh $(1))))$(source_date_epoch/$(1))
PKG_SOURCE_DATE_EPOCH = $(if $(DUMP),,$(call source_date_epoch,$(if \
	$(wildcard $(PKG_BUILD_DIR)/version.date),$(PKG_BUILD_DIR),$(CURDIR))))

ifeq ($(strip $(PKG_BUILD_PARALLEL)),0)
PKG_JOBS?=-j1
else
PKG_JOBS?=$(if $(PKG_BUILD_PARALLEL),$(MAKE_J),-j1)
endif

PKG_BUILD_FLAGS?=
__unknown_flags=$(filter-out no-iremap no-mips16 gc-sections no-gc-sections lto no-lto no-mold,$(PKG_BUILD_FLAGS))
ifneq ($(__unknown_flags),)
  $(error unknown PKG_BUILD_FLAGS: $(__unknown_flags))
endif

# $1=flagname, $2=default (0/1)
define pkg_build_flag
$(if $(filter no-$(1),$(PKG_BUILD_FLAGS)),0,$(if $(filter $(1),$(PKG_BUILD_FLAGS)),1,$(2)))
endef

ifeq ($(call pkg_build_flag,iremap,1),1)
  IREMAP_CFLAGS = $(call iremap,$(PKG_BUILD_DIR),$(notdir $(PKG_BUILD_DIR))) $(IREMAP_STAGING_DIR)
  TARGET_CFLAGS += $(IREMAP_CFLAGS)
endif
ifdef CONFIG_USE_MIPS16
  ifeq ($(call pkg_build_flag,mips16,1),1)
    TARGET_ASFLAGS_DEFAULT = $(filter-out -mips16 -minterlink-mips16,$(TARGET_CFLAGS))
    TARGET_CFLAGS += -mips16 -minterlink-mips16
    TARGET_CXXFLAGS += -mips16 -minterlink-mips16
  endif
endif
ifeq ($(call pkg_build_flag,gc-sections,$(if $(CONFIG_USE_GC_SECTIONS),1,0)),1)
  TARGET_CFLAGS+= -ffunction-sections -fdata-sections
  TARGET_CXXFLAGS+= -ffunction-sections -fdata-sections
  TARGET_LDFLAGS+= -Wl,--gc-sections
endif
ifeq ($(call pkg_build_flag,lto,$(if $(CONFIG_USE_LTO),1,0)),1)
  TARGET_CFLAGS+= -flto=auto -fno-fat-lto-objects
  TARGET_CXXFLAGS+= -flto=auto -fno-fat-lto-objects
  TARGET_LDFLAGS+= -flto=auto -fuse-linker-plugin
endif
ifdef CONFIG_USE_MOLD
  ifeq ($(call pkg_build_flag,mold,1),1)
    TARGET_LINKER:=mold
  endif
endif

# loongarch64 sets CONFIG_PAGE_SIZE_16KB, all other targets set CONFIG_PAGE_SIZE_4KB only.
ifeq ($(ARCH),loongarch64)
  TARGET_CFLAGS += -Wl,-z,max-page-size=16384
  TARGET_LDFLAGS += -zmax-page-size=16384
else
  TARGET_CFLAGS += -Wl,-z,max-page-size=4096
  TARGET_LDFLAGS += -zmax-page-size=4096
endif

ATOMIC64_DEPENDS:=+!HAS_ATOMIC64:libatomic

include $(INCLUDE_DIR)/hardening.mk
include $(INCLUDE_DIR)/prereq.mk
include $(INCLUDE_DIR)/unpack.mk
include $(INCLUDE_DIR)/depends.mk

ifneq ($(GIT_SRC_CHECKOUT_DIR),)
  USE_GIT_SRC_CHECKOUT:=1
  QUILT:=1
endif
ifneq ($(GIT_TREE_OVERRIDE_DIR),)
  USE_GIT_TREE:=1
  QUILT:=1
endif
ifdef USE_SOURCE_DIR
  QUILT:=1
endif
ifneq ($(wildcard $(PKG_BUILD_DIR)/.source_dir),)
  QUILT:=1
endif

include $(INCLUDE_DIR)/quilt.mk
ifeq ($(NATIVE_USERSPACE_BUILD),1)
  APK_ELF_REBUILD_LEDGER := $(TOPDIR)/configs/native-apk-releases.mk
else
  APK_ELF_REBUILD_LEDGER := $(TOPDIR)/configs/apk-elf-rebuilds.mk
endif
-include $(APK_ELF_REBUILD_LEDGER)

# Migration outputs are already allocated package identities. A recipe release
# must not adopt one as a new source version after the exact input mapping ends.
# Anchor the key with the upstream version, which can itself contain underscores
# or "-r", rather than splitting package/version names at underscores.
elf_rebuild_upstream = $(patsubst %-r$(lastword $(subst -r, ,$(1))),%,$(1))
elf_rebuild_reserved_versions = $(sort $(foreach entry,\
	$(filter ELF_REBUILD_$(1)_$(call elf_rebuild_upstream,$(2)) \
		ELF_REBUILD_$(1)_$(call elf_rebuild_upstream,$(2))-r%,$(.VARIABLES)),\
	$($(entry))))

define CheckElfRebuildVersion
  $(if $(ELF_REBUILD_$(1)_$(2)),,\
    $(if $(filter $(2),$(call elf_rebuild_reserved_versions,$(1),$(2))),\
      $(error $(1): recipe version $(2) is reserved by the ELF metadata migration; choose a PKG_RELEASE newer than the reserved versions [$(call elf_rebuild_reserved_versions,$(1),$(2))] or update the upstream version)))
endef

find_library_dependency_names = \
	$(foreach d,$(filter-out $(BUILD_PACKAGES),$(call _dep_closure,$(Package/$(1)/depends),)),\
		$(if $(filter undefined,$(origin Package/$(d)/install)),$(d)))

_dep_closure = $(if $(strip $(1)),\
	$(call _dep_closure,\
		$(filter-out $(2) $(1),$(sort $(foreach d,$(1),$(Package/$(d)/depends)))),\
		$(sort $(2) $(1))),\
	$(2))

library_abi_stamps = $(foreach dep,$(filter-out $(BUILD_PACKAGES),$(1)),\
	$(if $(filter undefined,$(origin Package/$(dep)/install)),\
		$(wildcard $(PKG_INFO_DIR)/$(dep).version $(PKG_INFO_DIR)/$(dep).sonames)))

# Each native APK records its imports. Adding a library to a provider cannot
# break an existing link. If a required SONAME is missing, or there is no
# previous inventory, keep all the ABI stamps. Always track ABI package names.
# Declared sibling libraries share this build. Count their previous provides
# without adding circular edges back to our own staging stamps.
native_sibling_provides = $(foreach dep,$(1),\
	$(if $(filter undefined,$(origin Package/$(dep)/install)),,$(PKG_BUILD_DIR)/.pkgdir/$(dep).elf.provides))
native_missing_sonames = $(filter-out $(patsubst %=0,%,$(foreach f,$(filter %.sonames,$(1)) $(2),$(file <$(f)))),\
	$(filter so:% so32:%,$(file <$(3))))
native_abi_stamps = $(if $(wildcard $(3)),\
	$(if $(call native_missing_sonames,$(1),$(2),$(3)),$(1),$(filter %.version,$(1))),$(1))
# The top-level config can enable packages built by other variants of this
# recipe. Only the outputs selected by BuildTarget have imports in this tree.
# M2 also supplies libraries linked implicitly by the compiler or build root.
native_library_dependencies = $(if $(filter $(1),$(NATIVE_PUBLISH_PKGS)),\
	$(call native_abi_stamps,$(call library_abi_stamps,$(2)) $(wildcard $(PKG_INFO_DIR)/.m2.sonames),\
		$(call native_sibling_provides,$(2)),$(PKG_BUILD_DIR)/.pkgdir/$(1).elf.depends))
find_library_dependencies = $(if $(and $(NATIVE_DAILY_USERSPACE),$(CONFIG_USE_APK)),\
	$(call native_library_dependencies,$(1),$(call _dep_closure,$(Package/$(1)/depends) $(IDEPEND_$(1)) $(NATIVE_RESOLVED_DEV_DEPENDS),)),\
	$(call library_abi_stamps,$(call find_library_dependency_names,$(1))))

# Only an ELF import can add an exact private-library owner version. Keep
# the full closure for new outputs, incomplete records and all ELF payloads.
find_private_library_dependencies = $(if $(call native_no_elf_payload,$(PKG_BUILD_DIR)/.pkgdir/$(1)),,\
	$(foreach dep,$(call find_library_dependency_names,$(1)),$(wildcard $(PKG_INFO_DIR)/$(dep).private)))


# External modules follow every kernel generation. Native userspace recipes
# also include kernel.mk for paths and feature tests. Only those consuming
# the sequence itself need to list it in PKG_CONFIG_DEPENDS.
ifneq ($(LINUX_DIR),)
  PKG_CONFIG_DEPENDS += CONFIG_OPENWRT_KERNEL_UPGRADE
  ifneq ($(NATIVE_USERSPACE_BUILD),1)
    PKG_CONFIG_DEPENDS += CONFIG_OPENWRT_KERNEL_SEQUENCE
  endif
endif

PKG_DIR_NAME:=$(lastword $(subst /,$(space),$(CURDIR)))
STAMP_NO_AUTOREBUILD=$(wildcard $(PKG_BUILD_DIR)/.no_autorebuild)
PREV_STAMP_PREPARED:=$(if $(STAMP_NO_AUTOREBUILD),$(wildcard $(PKG_BUILD_DIR)/.prepared*))
# M2 reads recipe inputs before mkhash exists. APK reuse still needs build rules
# with the actual stamps and source archive checks.
ifeq ($(MAKECMDGOALS),native-build-inputs)
  ifneq ($(NATIVE_APK_REUSE_INPUTS),1)
    PKG_INPUTS_ONLY:=1
  endif
endif
ifneq ($(PREV_STAMP_PREPARED),)
  STAMP_PREPARED:=$(PREV_STAMP_PREPARED)
  CONFIG_AUTOREBUILD:=
else
  STAMP_PREPARED=$(PKG_BUILD_DIR)/.prepared$(if $(QUILT)$(DUMP)$(PKG_INPUTS_ONLY),,_$(PKG_FILES_MD5)_$(call confvar,CONFIG_AUTOREMOVE $(PKG_PREPARED_DEPENDS)))
endif
STAMP_CONFIGURED=$(PKG_BUILD_DIR)/.configured$(if $(DUMP)$(PKG_INPUTS_ONLY),,_$(call confvar,$(PKG_CONFIG_DEPENDS)))
STAMP_CONFIGURED_WILDCARD=$(PKG_BUILD_DIR)/.configured_*
STAMP_BUILT:=$(PKG_BUILD_DIR)/.built
STAMP_INSTALLED:=$(STAGING_DIR)/stamp/.$(PKG_DIR_NAME)$(if $(BUILD_VARIANT),.$(BUILD_VARIANT),)_installed

STAGING_FILES_LIST:=$(PKG_DIR_NAME)$(if $(BUILD_VARIANT),.$(BUILD_VARIANT),).list
STAGING_TMP_DIR:=$(TMP_DIR)/stage-$(PKG_DIR_NAME)$(if $(BUILD_VARIANT),.$(BUILD_VARIANT),)

STAGE_DEV = $(if $(wildcard $(STAGING_DIR_HOST)/bin/python3),$(STAGING_DIR_HOST)/bin/python3,python3) "$(SCRIPT_DIR)/stage-package.py" --root "$(STAGING_DIR)" \
	--lock "$(TMP_DIR)/.staging-dir.flock" --manifest "$(STAGING_DIR)/packages/$(STAGING_FILES_LIST)"

define CleanStaging
	rm -f $(STAMP_INSTALLED)
	$(STAGE_DEV)
endef


PKG_INSTALL_STAMP:=$(PKG_INFO_DIR)/$(PKG_DIR_NAME).$(if $(BUILD_VARIANT),$(BUILD_VARIANT),default).install

# Normalize package SOURCE entry to pack reproducible package
# If we are packing a package with OpenWrt buildroot:
# - Replace package/... with feeds/base/...
# If we are packing a package with SDK:
# - Replace feeds/.*_root/... with feeds/.*/... and remove
#   the intermediate directory to reflect what the symbolic link
#   points to.
#   Example:
#   Feed link: feeds/base_root/package -> feeds/base
#   Package: feeds/base_root/package/system/uci -> feeds/base/system/uci
ifeq ($(DUMP),)
  __pkg_base_path:=$(patsubst $(TOPDIR)/%,%,$(CURDIR))
  __pkg_provider_path:=$(word 1,$(subst /, ,$(__pkg_base_path)))
  ifeq ($(__pkg_provider_path), feeds)
    __pkg_feed_path:=$(word 2,$(subst /, ,$(__pkg_base_path)))
    __pkg_feed_name:=$(patsubst %_root,%,$(__pkg_feed_path))
    ifneq ($(__pkg_feed_path),$(__pkg_feed_name))
      __pkg_feed_realpath:=$(realpath $(TOPDIR)/feeds/$(__pkg_feed_name))
      __pkg_feed_dir:=$(patsubst $(TOPDIR)/feeds/$(__pkg_feed_path)/%,%,$(__pkg_feed_realpath))
      __pkg_path:=$(patsubst feeds/$(__pkg_feed_path)/$(__pkg_feed_dir)/%,%,$(__pkg_base_path))
    else
      __pkg_path:=$(patsubst feeds/$(__pkg_feed_path)/%,%,$(__pkg_base_path))
    endif
    __pkg_source_makefile:=$(TOPDIR)/feeds/$(__pkg_feed_name)/$(__pkg_path)
  else ifeq ($(__pkg_provider_path), package)
    # Track 1 historically used package/... in signed APKs. Firmware and
    # the virtual kernel can keep their version across kernel generations.
    ifeq ($(NATIVE_KERNEL_PHASE),1)
      __pkg_source_makefile:=$(CURDIR)
    else
      __pkg_source_makefile:=$(TOPDIR)/feeds/base/$(patsubst package/%,%,$(__pkg_base_path))
    endif
  endif
endif

include $(INCLUDE_DIR)/package-defaults.mk
include $(INCLUDE_DIR)/package-dumpinfo.mk
include $(INCLUDE_DIR)/package-pack.mk
include $(INCLUDE_DIR)/package-bin.mk
include $(INCLUDE_DIR)/autotools.mk

_pkg_target:=$(if $(QUILT),,.)

override MAKEFLAGS=
CONFIG_SITE_BASE:=$(INCLUDE_DIR)/site/$(ARCH)
CONFIG_SITE:=$(INCLUDE_DIR)/site/cache
# Set PKG_CONFIGURE_CACHE:=1 to keep the autoconf result cache of this package
# between builds. Opt in only after you check that the package configures the
# same way with a warm cache as it does without one. A configure script that
# changes CPPFLAGS or CFLAGS inside an AC_CACHE_VAL body is not safe: a warm
# cache restores the value and skips the change. Compare the generated
# Makefile, not only config.h, because that is where the difference shows.
PKG_CONFIGURE_CACHE_FILE = $(CONFIGURE_CACHE_BASE)/$(TOOLCHAIN_DIR_NAME)/$(notdir $(PKG_BUILD_DIR))/$(call strhash,$(TOPDIR) $(BUILD_VARIANT) $(CONFIGURE_ARGS) $(CONFIGURE_VARS)).cache
CUR_MAKEFILE:=$(filter-out Makefile,$(firstword $(MAKEFILE_LIST)))
SUBMAKE:=$(NO_TRACE_MAKE) $(if $(CUR_MAKEFILE),-f $(CUR_MAKEFILE))
PKG_CONFIG_PATH=$(STAGING_DIR)/usr/lib/pkgconfig:$(STAGING_DIR)/usr/share/pkgconfig
unexport QUIET CONFIG_SITE CONFIG_SITE_BASE

ifeq ($(DUMP)$(filter prereq clean refresh update,$(MAKECMDGOALS)),)
  ifneq ($(if $(QUILT),,$(CONFIG_AUTOREBUILD)),)
    define Build/Autoclean
      ifneq ($(PKG_PREPARE_CONTENT_HASH),1)
        $(PKG_BUILD_DIR)/.dep_files: $(STAMP_PREPARED)
        $(call rdep,${CURDIR} $(PKG_FILE_DEPENDS),$(STAMP_PREPARED),$(PKG_BUILD_DIR)/.dep_files,-x "*/.dep_*")
      endif
      $(if $(filter prepare,$(MAKECMDGOALS)),,$(call rdep,$(PKG_BUILD_DIR),$(STAMP_BUILT),, \
        -x "*/.dep_*" -x "*/ipkg*" -x "$(PKG_BUILD_DIR)/apk-*" \
        $(foreach output,$(PKG_BUILD_OUTPUT_FILES),-x "$(output)")))
    endef
  endif
endif

ifdef USE_GIT_SRC_CHECKOUT
  Build/Prepare/Default = $(call Prepare/git-src,$(PKG_BUILD_DIR),$(GIT_SRC_CHECKOUT_DIR))
endif
ifdef USE_GIT_TREE
  Build/Prepare/Default = $(call Prepare/git-src,$(PKG_BUILD_DIR),$(CURDIR)/git-src)
endif
ifdef USE_SOURCE_DIR
  define Build/Prepare/Default
	rm -rf $(PKG_BUILD_DIR)
	$(if $(wildcard $(USE_SOURCE_DIR)/*),,@echo "Error: USE_SOURCE_DIR=$(USE_SOURCE_DIR) path not found"; false)
	ln -snf $(USE_SOURCE_DIR) $(PKG_BUILD_DIR)
	touch $(PKG_BUILD_DIR)/.source_dir
  endef
endif

define Build/Exports/Default
  $(1) : export ACLOCAL_INCLUDE=$$(foreach p,$$(wildcard $$(STAGING_DIR)/usr/share/aclocal $$(STAGING_DIR)/usr/share/aclocal-* $$(STAGING_DIR_HOSTPKG)/share/aclocal $$(STAGING_DIR_HOSTPKG)/share/aclocal-* $$(STAGING_DIR)/host/share/aclocal $$(STAGING_DIR)/host/share/aclocal-*),-I $$(p))
  $(1) : export STAGING_PREFIX=$$(STAGING_DIR)/usr
  $(1) : export PATH=$$(TARGET_PATH_PKG)
  $(1) : export CONFIG_SITE:=$$(CONFIG_SITE)
  $(1) : export CONFIG_SITE_BASE:=$$(CONFIG_SITE_BASE)
  $(1) : export PKG_CONFIG_PATH:=$$(PKG_CONFIG_PATH)
  $(1) : export PKG_CONFIG_LIBDIR:=$$(PKG_CONFIG_PATH)
  $(1) : export GIT_CEILING_DIRECTORIES:=$$(BUILD_DIR)
endef
Build/Exports=$(Build/Exports/Default)

define Build/CoreTargets
  STAMP_PREPARED:=$$(STAMP_PREPARED)
  STAMP_CONFIGURED:=$$(STAMP_CONFIGURED)

  $(if $(filter 1,$(NATIVE_USERSPACE_BUILD)),$(Native/CoreTargets))
  $(if $(QUILT),$(Build/Quilt))
  $(call Build/Autoclean)
  $(call DefaultTargets)

  $(if $(PKG_INPUTS_ONLY),,$(call check_download_integrity))

  download:
	$(foreach hook,$(Hooks/Download),
		$(call $(hook))$(sep)
	)

  $(STAMP_PREPARED) : export PATH=$$(TARGET_PATH_PKG)
  $(STAMP_PREPARED): $(STAMP_PREPARED_DEPENDS)
	$(call BuildTimeLog,begin,prepare)
	@-rm -rf $(PKG_BUILD_DIR)
	@mkdir -p $(PKG_BUILD_DIR)
	touch $$@_check
	$(if $(filter 1,$(NATIVE_USERSPACE_BUILD)),$(Native/RefreshOverlayForBuild))
	$(foreach hook,$(Hooks/Prepare/Pre),$(call $(hook))$(sep))
	$(Build/Prepare)
	$(foreach hook,$(Hooks/Prepare/Post),$(call $(hook))$(sep))
	touch $$@
	$(call BuildTimeLog,end,prepare)

  $(call Build/Exports,$(STAMP_CONFIGURED))
  $(if $(and $(CONFIGURE_CACHE_BASE),$(PKG_CONFIGURE_CACHE)),$(STAMP_CONFIGURED) : export CONFIGURE_CACHE_FILE:=$(PKG_CONFIGURE_CACHE_FILE))
  $(STAMP_CONFIGURED): $(STAMP_PREPARED) $(STAMP_CONFIGURED_DEPENDS)
	$(call BuildTimeLog,begin,configure)
	rm -f $(STAMP_CONFIGURED_WILDCARD)
	$(if $(filter 1,$(NATIVE_USERSPACE_BUILD)),$(Native/RefreshOverlayForBuild))
	$(foreach hook,$(Hooks/Configure/Pre),$(call $(hook))$(sep))
	$(Build/Configure)
	$(foreach hook,$(Hooks/Configure/Post),$(call $(hook))$(sep))
	touch $$@
	$(call BuildTimeLog,end,configure)

  $(call Build/Exports,$(STAMP_BUILT))
  ifeq ($(NATIVE_REPACK_ONLY),1)
    ifeq ($(and $(filter m1 m2-base,$(NATIVE_BOOTSTRAP_STAGE)),$(filter gcc glibc zlib zstd,$(PKG_NAME)),$(NATIVE_SELECT_PACKAGES)),)
      $$(error Only staged toolchain packages can use NATIVE_REPACK_ONLY)
    endif
  $(STAMP_BUILT): $(NATIVE_WORK_DIR)/install-verified
	test -d "$(PKG_INSTALL_DIR)"
	touch $$@
  else
  $(STAMP_BUILT): $(STAMP_CONFIGURED) $(STAMP_BUILT_DEPENDS)
	$(call BuildTimeLog,begin,compile)
	rm -f $$@
	touch $$@_check
	$(if $(filter 1,$(NATIVE_USERSPACE_BUILD)),$(Native/RefreshOverlayForBuild))
	$(foreach hook,$(Hooks/Compile/Pre),$(call $(hook))$(sep))
	$(Build/Compile)
	$(foreach hook,$(Hooks/Compile/Post),$(call $(hook))$(sep))
	$(Build/Install)
	$(foreach hook,$(Hooks/Install/Post),$(call $(hook))$(sep))
	touch $$@
	$(call BuildTimeLog,end,compile)
  endif

  $(STAMP_INSTALLED) : export PATH=$$(TARGET_PATH_PKG)
  $(STAMP_INSTALLED): $(STAMP_BUILT) $(SCRIPT_DIR)/stage-package.py
	$(call BuildTimeLog,begin,install)
	rm -rf $(STAGING_TMP_DIR)
	mkdir -p $(STAGING_TMP_DIR)/host $(STAGING_DIR)/packages
	$(foreach hook,$(Hooks/InstallDev/Pre),\
		$(call $(hook),$(STAGING_TMP_DIR),$(STAGING_TMP_DIR)/host)$(sep)\
	)
	$(call Build/InstallDev,$(STAGING_TMP_DIR),$(STAGING_TMP_DIR)/host)
	$(foreach hook,$(Hooks/InstallDev/Post),\
		$(call $(hook),$(STAGING_TMP_DIR),$(STAGING_TMP_DIR)/host)$(sep)\
	)
	$(STAGE_DEV) --source "$(STAGING_TMP_DIR)"
	rm -rf $(STAGING_TMP_DIR)
	touch $$@
	$(call BuildTimeLog,end,install)

  ifneq ($(NATIVE_USERSPACE_BUILD),1)
    ifdef Build/InstallDev
      $(_pkg_target)compile: $(STAMP_INSTALLED)
    endif
  endif

  $(_pkg_target)prepare: $(STAMP_PREPARED)
  $(_pkg_target)configure: $(STAMP_CONFIGURED)
  $(_pkg_target)dist: $(STAMP_CONFIGURED)
  $(_pkg_target)distcheck: $(STAMP_CONFIGURED)

  ifneq ($(CONFIG_AUTOREMOVE),)
    compile:
		-touch -r $(PKG_BUILD_DIR)/.built $(PKG_BUILD_DIR)/.autoremove 2>/dev/null >/dev/null
		$(FIND) $(PKG_BUILD_DIR) -mindepth 1 -maxdepth 1 -not '(' -type f -and -name '.*' -and -size 0 ')' -and -not -name '.pkgdir' -and -not -name 'version.date'  -print0 | \
			$(XARGS) -0 rm -rf
  endif
endef

define Build/DefaultTargets
  $(if $(PKG_SKIP_DOWNLOAD),,$(if $(strip $(PKG_SOURCE_URL)),$(call Download,default)))
  $(if $(DUMP),,$(Build/CoreTargets))

  define Build/DefaultTargets
  endef
endef

define BuildPackage
  $(if $(filter 1,$(NATIVE_USERSPACE_BUILD)),\
    $(if $(strip $(NATIVE_SELECT_PACKAGES)),\
      $(eval CONFIG_PACKAGE_$(1):=$(if $(filter $(1),$(NATIVE_SELECT_PACKAGES)),y,)),\
      $(if $(filter 1,$(NATIVE_BUILD_ALL_SUBPKGS)),$(eval CONFIG_PACKAGE_$(1):=y))))
  $(eval $(Package/Default))
  $(eval $(Package/$(1)))
  $(if $(and $(filter 1,$(NATIVE_USERSPACE_BUILD)),$(NATIVE_RUNTIME_DEPENDS_CONFIG),$(if $(DUMP),,1)),\
    $(eval DEPENDS += $(call qstrip,$(CONFIG_$(NATIVE_RUNTIME_DEPENDS_CONFIG)))))
  $(if $(and $(CONFIG_USE_APK),$(APK_ELF_REBUILD_LEDGER)),$(call CheckElfRebuildVersion,$(1),$(VERSION)))
  $(if $(and $(CONFIG_USE_APK),$(APK_ELF_REBUILD_LEDGER)),$(eval VERSION:=$(or $(ELF_REBUILD_$(1)_$(VERSION)),$(VERSION))))

  # Add an implicit self-provide. apk can't handle self provides, be it
  # versioned or virtual, so opt for a suffix instead. This allows several
  # variants to provide the same virtual package without adding extra provides
  # to the default one, e.g. wget implicitly provides wget-any and is marked as
  # default, so wget-ssl can explicitly provide @wget-any as well.
  $(eval PROVIDES:=$(strip @$(1)-any $(PROVIDES)))

ifndef Package/$(1)/description
define Package/$(1)/description
	$(TITLE)
endef
endif

  BUILD_PACKAGES += $(1)

  $(foreach FIELD, TITLE CATEGORY SECTION VERSION,
    ifeq ($($(FIELD)),)
      $$(error Package/$(1) is missing the $(FIELD) field)
    endif
  )

  $(if $(DUMP), \
    $(if $(CHECK),,$(Dumpinfo/Package)), \
    $(foreach target, \
      $(if $(Package/$(1)/targets),$(Package/$(1)/targets), \
        $(if $(PKG_TARGETS),$(PKG_TARGETS), ipkg) \
      ), $(if $(or $(CONFIG_PACKAGE_$(1)),$(DEVELOPER),$(filter undefined,$(origin BuildTarget/$(target)/disabled))), \
	$(BuildTarget/$(target)),$(BuildTarget/$(target)/disabled)) \
    ) \
  )
  # IDEPEND includes configuration-dependent dependencies resolved by the
  # package target that may not have been available during the metadata scan.
  $(if $(CONFIG_PACKAGE_$(1))$(DEVELOPER), \
    $(STAMP_PREPARED): $$(if $(QUILT)$(DUMP),,$$(call find_library_dependencies,$(1))))
  $(call Native/CompilerDependency,$(1))
  $(if $(PKG_HOST_ONLY),,$(call Build/DefaultTargets,$(1)))
endef

define pkg_install_files
	$(foreach install_file,$(1),$(INSTALL_DIR) $(3)/`dirname $(install_file)`; $(INSTALL_DATA) $(2)/$(install_file) $(3)/`dirname $(install_file)`;)
endef

define pkg_install_bin
	$(foreach install_apps,$(1),$(INSTALL_DIR) $(3)/`dirname $(install_apps)`; $(INSTALL_BIN) $(2)/$(install_apps) $(3)/`dirname $(install_apps)`;)
endef

Build/Prepare=$(call Build/Prepare/Default,)
Build/Configure=$(call Build/Configure/Default,)
Build/Compile=$(call Build/Compile/Default,$(if $(PKG_SUBDIRS),SUBDIRS='$$$$(wildcard $(PKG_SUBDIRS))'))
Build/Install=$(if $(PKG_INSTALL),$(call Build/Install/Default,))
Build/Dist=$(call Build/Dist/Default,)
Build/DistCheck=$(call Build/DistCheck/Default,)

ifeq ($(NATIVE_USERSPACE_BUILD),1)
  include $(INCLUDE_DIR)/native-package.mk
endif

.NOTPARALLEL:

.PHONY: prepare-package-install
prepare-package-install:
	@mkdir -p $(PKG_INFO_DIR)
	@rm -f $(PKG_INSTALL_STAMP)
	@echo "$(filter-out essential nonshared,$(PKG_FLAGS))" > $(PKG_INSTALL_STAMP).flags

$(PACKAGE_DIR):
	mkdir -p $@

compile: prepare-package-install
.install: .compile
install: compile

force-clean-build: FORCE
	rm -rf $(PKG_BUILD_DIR)

clean-build: $(if $(wildcard $(PKG_BUILD_DIR)/.autoremove),force-clean-build)

clean: force-clean-build
	$(CleanStaging)
	$(call Build/UninstallDev,$(STAGING_DIR),$(STAGING_DIR)/host)
	$(Build/Clean)

dist:
	$(Build/Dist)

distcheck:
	$(Build/DistCheck)
