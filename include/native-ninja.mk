# SPDX-License-Identifier: GPL-2.0-only
# A compiler cache must not cause a Rust/LLVM bootstrap in a small profile.
# native-prep adds the signed tool only to graphs already building Rust.
NATIVE_CPP_CACHE ?= 1
ifeq ($(strip $(NATIVE_BOOTSTRAP_STAGE)$(NATIVE_KERNEL_PHASE)$(NATIVE_KERNEL_TOOLS)$(filter 1,$(NATIVE_ALLOW_M2_EXPERIMENTAL))),)
ifneq ($(and $(filter 1,$(NATIVE_CPP_CACHE)),$(filter custom/sccache,$(package-y) $(package-m))),)
  # Walk the resolved Make graph before adding the tool's own consumers.
  # This also handles indirect, conditional dependencies of rustc and LLVM.
  native_cache_closure = $(if $(strip $(1)),\
	$(call native_cache_closure,$(filter-out $(1) $(2),$(sort $(foreach node,$(1),$($(node))))),$(sort $(1) $(2))),$(2))
  native_cache_exclude := $(call native_cache_closure,package/custom/sccache/compile,) \
	$(addprefix package/,$(addsuffix /compile,$(NATIVE_SATISFIED_BUILDDIRS)))
  # dumpinfo records canonical paths, including indirect adapters (Qt, KDE, GNOME).
  native_cache_adapters := $(realpath $(INCLUDE_DIR)/cmake.mk $(INCLUDE_DIR)/meson.mk)
  native_cache_consumers := $(filter-out $(native_cache_exclude),$(foreach src,$(sort $(package-y) $(package-m)),\
	$(if $(filter $(native_cache_adapters),$(file <$(TMP_DIR)/info/.scan-inputs-$(subst /,_,$(src)))),package/$(src)/compile)))
  ifneq ($(strip $(native_cache_consumers)),)
    $(foreach target,$(native_cache_consumers),$(eval $(target) += package/custom/sccache/compile))
    # subdir.mk copies prerequisites to parallel variants, but private exports
    # apply only to the target that actually starts each package submake.
    native_cache_variant_targets := $(foreach recipe,$(patsubst %/compile,%,$(native_cache_consumers)),\
	$(if $($(recipe)/parallel-variants),$(foreach variant,$(call subdir_variants,$(recipe)),$(recipe)/$(variant)/compile)))
    $(native_cache_consumers) $(native_cache_variant_targets): private export NATIVE_CPP_CACHE_TOOL := sccache
  endif
endif
endif
