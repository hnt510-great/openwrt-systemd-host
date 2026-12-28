# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk
PKG_NAME:=gcc-offload-nvptx
SCAN_DEPS = ../gcc-addon.mk ../gcc-addon-pack.mk
GCC_ADDON:=nvptx
GCC_DEVICE:=nvptx-none
include $(TOPDIR)/package/devel/gcc-addon.mk

define Package/gcc-offload-nvptx
  $(call Package/gcc-addon)
  TITLE:=GCC offload compiler for NVIDIA PTX
  DEPENDS+=+gcc-plugin-nvptx
endef

$(eval $(call BuildPackage,gcc-offload-nvptx))
