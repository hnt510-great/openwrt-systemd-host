# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=corrosion
PKG_VERSION:=0.6.1
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/corrosion-rs/corrosion/tar.gz/v$(PKG_VERSION)?
PKG_HASH:=e9e95b1ee2bad52681f347993fb1a5af5cce458c5ce8a2636c9e476e4babf8e3
PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=LICENSE

NATIVE_TOOL_DEPENDS:=cmake ninja

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/rust-values.mk
include $(INCLUDE_DIR)/cmake.mk

CMAKE_OPTIONS += \
	-DCORROSION_BUILD_TESTS=OFF \
	-DCORROSION_INSTALL_ONLY=ON

define Package/corrosion
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=CMake integration for Cargo projects
  URL:=https://corrosion-rs.github.io/corrosion/
  DEPENDS:=$(RUST_ARCH_DEPENDS) +cmake +cargo
endef

define Package/corrosion/install
	$(INSTALL_DIR) $(1)/usr/lib/cmake $(1)/usr/share/cmake
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/cmake/Corrosion $(1)/usr/lib/cmake/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/cmake/* $(1)/usr/share/cmake/
endef

$(eval $(call BuildPackage,corrosion))
