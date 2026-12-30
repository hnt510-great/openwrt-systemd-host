# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=amd64-module-config
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

TRELAY_FILES:=$(TOPDIR)/package/kernel/trelay/files
PKG_FILE_DEPENDS:=$(TRELAY_FILES)
NATIVE_INPUT_FILES:=$(wildcard $(TRELAY_FILES)/*)

include $(INCLUDE_DIR)/package.mk

# Keep m requests in the feed. An explicit standalone driver option or an
# installed legacy driver request also brings its systemd configuration.
define Package/gpio-nct5104d-config
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Probe NCT5104D GPIO on amd64
  DEPENDS:=@NATIVE_AMD64_GPIO_NCT5104D
  DEFAULT:=PACKAGE_kmod-gpio-nct5104d if PACKAGE_kmod-gpio-nct5104d,y if NATIVE_AMD64_GPIO_NCT5104D
  HIDDEN:=1
  PKGARCH:=all
endef

define Package/trelay-config
  SECTION:=net
  CATEGORY:=Network
  TITLE:=Trivial Ethernet Relay configuration on amd64
  DEPENDS:=@NATIVE_AMD64_TRELAY +ip
  DEFAULT:=PACKAGE_kmod-trelay if PACKAGE_kmod-trelay,y if NATIVE_AMD64_TRELAY
  HIDDEN:=1
  PKGARCH:=all
endef

define Build/Configure
endef

define Build/Compile
endef

define Package/gpio-nct5104d-config/install
	$(INSTALL_DIR) $(1)/usr/lib/modules-load.d
	echo gpio-nct5104d > $(1)/usr/lib/modules-load.d/gpio-nct5104d.conf
endef

define Package/trelay-config/conffiles
/etc/config/trelay
endef

define Package/trelay-config/install
	$(INSTALL_DIR) $(1)/usr/lib/modules-load.d
	echo trelay > $(1)/usr/lib/modules-load.d/trelay.conf
	$(INSTALL_DIR) $(1)/etc/hotplug.d/net $(1)/etc/init.d $(1)/etc/config
	$(INSTALL_CONF) $(TRELAY_FILES)/trelay.hotplug $(1)/etc/hotplug.d/net/50-trelay
	$(INSTALL_BIN) $(TRELAY_FILES)/trelay.init $(1)/etc/init.d/trelay
	$(INSTALL_CONF) $(TRELAY_FILES)/trelay.config $(1)/etc/config/trelay
endef

$(eval $(call BuildPackage,gpio-nct5104d-config))
$(eval $(call BuildPackage,trelay-config))
