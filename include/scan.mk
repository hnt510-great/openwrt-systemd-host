TMP_DIR?=$(TOPDIR)/tmp
ifeq ($(NATIVE_BUILD),1)
  ifeq ($(abspath $(TMP_DIR)),$(abspath $(TOPDIR)/tmp))
    $(error NATIVE_BUILD=1 must not run include/scan.mk against shared top-level tmp/.packageinfo)
  endif
endif

include $(TOPDIR)/include/verbose.mk
include $(TOPDIR)/rules.mk
TMP_DIR?=$(TOPDIR)/tmp

all: $(TMP_DIR)/.$(SCAN_TARGET)

SCAN_TARGET ?= packageinfo
SCAN_NAME ?= package
SCAN_DIR ?= package
TARGET_STAMP:=$(TMP_DIR)/info/.files-$(SCAN_TARGET).stamp
FILELIST:=$(TMP_DIR)/info/.files-$(SCAN_TARGET)-$(SCAN_COOKIE)
OVERRIDELIST:=$(TMP_DIR)/info/.overrides-$(SCAN_TARGET)-$(SCAN_COOKIE)

export ORIG_PATH:=$(if $(ORIG_PATH),$(ORIG_PATH),$(PATH))
export PATH:=$(STAGING_DIR_HOST)/bin:$(PATH)

define feedname
$(if $(patsubst feeds/%,,$(1)),,$(word 2,$(subst /, ,$(1))))
endef

ifeq ($(SCAN_NAME),target)
  SCAN_DEPS=image/Makefile profiles/*.mk $(TOPDIR)/include/kernel*.mk $(TOPDIR)/include/target.mk image/*.mk */target.mk config-* */config-* $(TOPDIR)/target/linux/generic/config-* $(TOPDIR)/target/linux/generic/kernel-*
else
  SCAN_DEPS=$(TOPDIR)/include/package*.mk $(TOPDIR)/include/rust-*.mk $(TOPDIR)/include/bpf.mk
ifeq ($(NATIVE_BUILD),1)
  SCAN_DEPS += $(TOPDIR)/include/native-package.mk $(TOPDIR)/include/kf6-package.mk \
	$(TOPDIR)/include/gnome-package.mk $(TOPDIR)/include/gnome-rust.mk \
	$(TOPDIR)/include/gobject-introspection.mk
endif
ifneq ($(call feedname,$(SCAN_DIR)),)
  SCAN_DEPS += $(TOPDIR)/feeds/$(call feedname,$(SCAN_DIR))/*.mk
endif
endif

ifeq ($(IS_TTY),1)
  ifneq ($(strip $(NO_COLOR)),1)
    define progress
	printf "\033[M\r$(1)" >&2;
    endef
  else
    define progress
	printf "\r$(1)" >&2;
    endef
  endif
else
  define progress
	:;
  endef
endif

define PackageDir
  $(TMP_DIR)/.$(SCAN_TARGET): $(TMP_DIR)/info/.$(SCAN_TARGET)-$(1)
  $(TMP_DIR)/info/.$(SCAN_TARGET)-$(1): $(SCAN_DIR)/$(2)/Makefile $(if $(call feedname,$(2)),$(wildcard $(TOPDIR)/feeds/$(call feedname,$(2))/*.mk)) $(foreach DEP,$(DEPS_$(SCAN_DIR)/$(2)/Makefile) $(SCAN_DEPS),$(wildcard $(if $(filter /%,$(DEP)),$(DEP),$(SCAN_DIR)/$(2)/$(DEP))))
	@set -e; fragment=$$$$(mktemp "$$@.XXXXXX"); diagnostic="$$$$fragment.log"; \
	trap 'rm -f "$$$$fragment" "$$$$diagnostic"' EXIT; \
	$$(call progress,Collecting $(SCAN_NAME) info: $(SCAN_DIR)/$(2)) \
	{ echo Source-Makefile: $(SCAN_DIR)/$(2)/Makefile; \
		$(if $(3),echo Override: $(3),true); \
		$(if $(findstring c,$(OPENWRT_VERBOSE)),$(MAKE),$(NO_TRACE_MAKE) --no-print-dir) -r DUMP=1 FEED="$(call feedname,$(2))" -C $(SCAN_DIR)/$(2) $(SCAN_MAKEOPTS) 2>"$$$$diagnostic" || { \
			rc=$$$$?; mkdir -p "$(TOPDIR)/logs/$(SCAN_DIR)/$(2)"; \
			cat "$$$$diagnostic" >&2; \
			mv "$$$$diagnostic" "$(TOPDIR)/logs/$(SCAN_DIR)/$(2)/dump.txt"; exit $$$$rc; \
		}; \
		$(if $(findstring c,$(OPENWRT_VERBOSE)),cat "$$$$diagnostic" >&2;) \
		echo; \
	} > "$$$$fragment"; \
	mv "$$$$fragment" $$@
endef

$(OVERRIDELIST):
	rm -f $(TMP_DIR)/info/.overrides-$(SCAN_TARGET)-*
	touch $@

ifeq ($(SCAN_NAME),target)
  GREP_STRING=BuildTarget
else
  GREP_STRING=(Build/DefaultTargets|BuildPackage|BuildContainer|BuildCompose|KernelPackage)
endif

$(FILELIST): $(OVERRIDELIST)
	rm -f $(TMP_DIR)/info/.files-$(SCAN_TARGET)-*
	find -L $(SCAN_DIR) -mindepth 1 $(if $(SCAN_DEPTH),-maxdepth $(SCAN_DEPTH)) $(SCAN_EXTRA) -name Makefile | xargs grep -aHE 'call $(GREP_STRING)' | sed -e 's#^$(SCAN_DIR)/##' -e 's#/Makefile:.*##' | uniq | awk -v of=$(OVERRIDELIST) -f include/scan.awk > $@

$(TMP_DIR)/info/.files-$(SCAN_TARGET).mk: $(FILELIST)
	( \
		cat $< | awk '{print "$(SCAN_DIR)/" $$0 "/Makefile" }' | xargs grep -HE '^ *SCAN_DEPS *= *' | awk -F: '{ gsub(/^.*DEPS *= */, "", $$2); print "DEPS_" $$1 "=" $$2 }'; \
		awk -F/ -v deps="$$DEPS" -v of="$(OVERRIDELIST)" ' \
		BEGIN { \
			while (getline < (of)) \
				override[$$NF]=$$0; \
			close(of) \
		} \
		{ \
			info=$$0; \
			gsub(/\//, "_", info); \
			dir=$$0; \
			pkg=""; \
			if($$NF in override) \
				pkg=override[$$NF]; \
			print "$$(eval $$(call PackageDir," info "," dir "," pkg "))"; \
		} ' < $<; \
		true; \
	) > $@.tmp
	mv $@.tmp $@

-include $(TMP_DIR)/info/.files-$(SCAN_TARGET).mk

$(TARGET_STAMP)::
	+( \
		$(NO_TRACE_MAKE) -f "$(TOPDIR)/include/scan.mk" $(FILELIST) || exit $$?; \
		MD5SUM=$$(cat $(FILELIST) $(OVERRIDELIST) | { \
			if [ -x "$(MKHASH)" ]; then "$(MKHASH)" md5; else md5sum; fi; \
		} | awk '{print $$1}'); \
		[ -f "$@.$$MD5SUM" ] || { \
			rm -f $@.*; \
			touch $@.$$MD5SUM; \
			touch $@; \
		} \
	)

$(TMP_DIR)/.$(SCAN_TARGET): $(TARGET_STAMP)
	$(call progress,Collecting $(SCAN_NAME) info: merging...)
	@set -e; out=$$(mktemp "$@.XXXXXX"); trap 'rm -f "$$out" "$$out.list"' EXIT; \
		awk '{gsub(/\//, "_", $$0);print "$(TMP_DIR)/info/.$(SCAN_TARGET)-" $$0}' $(FILELIST) > "$$out.list"; \
		xargs -r cat < "$$out.list" > "$$out"; mv "$$out" $@
	$(call progress,Collecting $(SCAN_NAME) info: done)
	echo

FORCE:
.PHONY: FORCE
.NOTPARALLEL:
