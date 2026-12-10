# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=corrosion
PKG_VERSION:=0.5.2
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/corrosion-rs/corrosion/tar.gz/v$(PKG_VERSION)?
PKG_HASH:=6bc02411e29183a896aa60c58db6819ec6cf57c08997481d0b0da9029356b529
PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=LICENSE

NATIVE_TOOL_DEPENDS:=cmake ninja rust cargo rust-std

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/rust-values.mk
include $(INCLUDE_DIR)/cmake.mk

CMAKE_OPTIONS += \
	-DCORROSION_BUILD_TESTS=OFF \
	-DCORROSION_DEV_MODE=OFF \
	-DCORROSION_NATIVE_TOOLING=OFF \
	-DCORROSION_INSTALL_EXECUTABLE=OFF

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
