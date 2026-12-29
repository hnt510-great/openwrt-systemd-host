# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=nat46-config
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

# 464xlat and MAP-T use /proc/net/nat46/control. Opening the proc file
# cannot trigger module auto-loading, so both protocols share one rule.
define Package/nat46-config
  SECTION:=net
  CATEGORY:=Network
  TITLE:=Load NAT46 for IPv6 transition protocols
  DEPENDS:=@NATIVE_AMD64_KERNEL @IPV6 +kmod-nat46
  PKGARCH:=all
endef

define Build/Compile
endef

define Package/nat46-config/install
	$(INSTALL_DIR) $(1)/usr/lib/modules-load.d
	echo nat46 > $(1)/usr/lib/modules-load.d/nat46.conf
endef

$(eval $(call BuildPackage,nat46-config))
