# Resolve overrides here, before any recursive Make changes directory.
ifneq ($(filter-out unified,$(NATIVE_KERNEL_BACKEND)),)
  $(error The legacy TOPDIR backend is retired. Use --verify-only or --migrate-from for v1)
endif
NATIVE_WORK_DIR ?= $(TOPDIR)/build_dir/native
ifndef NATIVE_KERNEL_DIR
  native_kernel_config := $(or $(NATIVE_CONFIG),$(TOPDIR)/.config)
  native_amd64 := $(filter CONFIG_NATIVE_AMD64_KERNEL=y,$(file <$(native_kernel_config)))
  NATIVE_KERNEL_DIR := $(NATIVE_WORK_DIR)/kernel$(if $(native_amd64),-amd64)
endif
NATIVE_KERNEL_MANIFEST ?= $(NATIVE_KERNEL_DIR)/kernel-manifest.json
native_path_vars := NATIVE_WORK_DIR NATIVE_KERNEL_DIR NATIVE_KERNEL_MANIFEST NATIVE_HOST_ROOT NATIVE_HOST_DIR NATIVE_M2_DIR NATIVE_ROOT_DIR NATIVE_ROOT_MANIFEST NATIVE_IMAGES_DIR NATIVE_REPO_DIR NATIVE_CONFIG
$(foreach v,$(native_path_vars),$(if $(strip $($(v))),$(eval override $(v) := $(abspath $(if $(filter /%,$($(v))),$($(v)),$(TOPDIR)/$($(v)))))))
export NATIVE_KERNEL_DIR NATIVE_KERNEL_MANIFEST
