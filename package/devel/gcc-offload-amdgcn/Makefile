# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk
PKG_NAME:=gcc-offload-amdgcn
SCAN_DEPS = ../gcc-addon.mk ../gcc-addon-pack.mk
GCC_ADDON:=amdgcn
GCC_DEVICE:=amdgcn-amdhsa
GCC_ADDON_TOOLS:=llvm-tools lld
include $(TOPDIR)/package/devel/gcc-addon.mk

# GCC 16's target libgfortran configure inherits FCFLAGS, not FCFLAGS_FOR_TARGET.
NATIVE_EXTRA_ENV += FCFLAGS="-O2 -ffile-prefix-map=/work=/usr/src/gcc-$(GCC_DEVICE)"

define Package/gcc-offload-amdgcn
  $(call Package/gcc-addon)
  TITLE:=GCC offload compiler for AMD GCN
  DEPENDS+=+gcc-plugin-amdgcn +rocm-runtime +llvm-tools +lld +@LLVM_TARGET_AMDGPU +@LLVM_ENABLE_LLD
endef

$(eval $(call BuildPackage,gcc-offload-amdgcn))
