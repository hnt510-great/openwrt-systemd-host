# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=rocm-runtime
PKG_VERSION:=6.4.4
PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),1)
PKG_SOURCE:=ROCR-Runtime-rocm-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/ROCm/ROCR-Runtime/tar.gz/refs/tags/rocm-$(PKG_VERSION)?
PKG_HASH:=bbc71e7f932ed218eca51a6ce9e437bb6c3118534d5be69bb957441bc3092a49
PKG_BUILD_DIR:=$(BUILD_DIR)/ROCR-Runtime-rocm-$(PKG_VERSION)
PKG_LICENSE:=NCSA
PKG_LICENSE_FILES:=LICENSE.txt
NATIVE_DEV_DEPENDS:=elfutils-dev libdrm-dev libnuma-dev llvm-dev
NATIVE_TOOL_DEPENDS:=cmake ninja pkgconf clang llvm-tools lld xxd

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk

define Package/rocm-runtime
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=AMD HSA runtime for GCC offloading
  DEPENDS:=@TARGET_x86_64 +libstdcpp +libdrm-amdgpu +libelf +libnuma +@LLVM_TARGET_AMDGPU +@LLVM_ENABLE_LLD
endef

# GCC OpenMP needs the HSA compute runtime and its trap and blit shaders.
CMAKE_OPTIONS += -DBUILD_SHARED_LIBS=ON -DIMAGE_SUPPORT=OFF

define Package/rocm-runtime/install
	$(INSTALL_DIR) $(1)/usr/lib $(1)/usr/share/licenses/rocm-runtime
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libhsa-runtime64.so.1* $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/LICENSE.txt $(1)/usr/share/licenses/rocm-runtime/
endef

$(eval $(call BuildPackage,rocm-runtime))
