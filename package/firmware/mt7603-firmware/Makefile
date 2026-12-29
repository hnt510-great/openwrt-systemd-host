# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=mt7603-firmware
PKG_RELEASE:=1
PKG_LICENSE:=LicenseRef-LICENCE.ralink-a-mediatek-company-firmware
PKG_LICENSE_FILES:=firmware/LICENSE

SCAN_DEPS = source.mk
include ./source.mk
PKG_SOURCE_SUBDIR=mt76-$(PKG_VERSION)
PKG_BUILD_DIR=$(BUILD_DIR)/$(PKG_NAME)/$(PKG_SOURCE_SUBDIR)

include $(INCLUDE_DIR)/package.mk

PKG_DEFAULT_DEPENDS:=

define Package/mt7603-firmware
  SECTION:=firmware
  CATEGORY:=Firmware
  TITLE:=MediaTek MT7603E PCI firmware
  URL:=https://github.com/openwrt/mt76
  DEPENDS:=@NATIVE_AMD64_KERNEL
  PKGARCH:=all
endef

define Build/Configure
endef

define Build/Compile
endef

define Package/mt7603-firmware/install
	$(INSTALL_DIR) $(1)/lib/firmware $(1)/usr/share/licenses/mt7603-firmware
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/firmware/mt7603_e{1,2}.bin $(1)/lib/firmware/
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/firmware/LICENSE $(1)/usr/share/licenses/mt7603-firmware/
endef

$(eval $(call BuildPackage,mt7603-firmware))
