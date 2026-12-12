# Resolve overrides here, before any recursive Make changes directory.
NATIVE_KERNEL_BACKEND ?= unified
ifneq ($(NATIVE_KERNEL_BACKEND),legacy)
  ifneq ($(NATIVE_KERNEL_BACKEND),unified)
    $(error NATIVE_KERNEL_BACKEND must be legacy or unified)
  endif
endif
NATIVE_WORK_DIR ?= $(TOPDIR)/build_dir/native
NATIVE_KERNEL_DIR ?= $(if $(filter unified,$(NATIVE_KERNEL_BACKEND)),$(NATIVE_WORK_DIR)/kernel,$(TOPDIR)/build_dir/kernel-tree)
NATIVE_KERNEL_MANIFEST ?= $(NATIVE_KERNEL_DIR)/kernel-manifest.json
native_path_vars := NATIVE_WORK_DIR NATIVE_KERNEL_DIR NATIVE_KERNEL_MANIFEST NATIVE_HOST_ROOT NATIVE_HOST_DIR NATIVE_M2_DIR NATIVE_ROOT_DIR NATIVE_ROOT_MANIFEST NATIVE_IMAGES_DIR NATIVE_REPO_DIR NATIVE_CONFIG
$(foreach v,$(native_path_vars),$(if $(strip $($(v))),$(eval override $(v) := $(abspath $(if $(filter /%,$($(v))),$($(v)),$(TOPDIR)/$($(v)))))))
export NATIVE_KERNEL_BACKEND NATIVE_KERNEL_DIR NATIVE_KERNEL_MANIFEST
