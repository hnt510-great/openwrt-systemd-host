# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

# Use the same UAPI release as package/kernel/cryptodev-linux. The headers
# are independent of the module ABI and require no configured kernel tree.
PKG_NAME:=cryptodev-headers
PKG_VERSION:=1.14
PKG_RELEASE:=1
PKG_SOURCE:=cryptodev-linux-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/cryptodev-linux/cryptodev-linux/tar.gz/cryptodev-linux-$(PKG_VERSION)?
PKG_HASH:=67223d5bee4749028e78e87372cee3bca79d9a20f7b6cb915aa080c59d2a2d98
PKG_LICENSE:=GPL-2.0
PKG_LICENSE_FILES:=COPYING

PKG_UNPACK = $(TAR) -C $(PKG_BUILD_DIR) --strip-components=1 -xzf $(DL_DIR)/$(PKG_SOURCE)

include $(INCLUDE_DIR)/package.mk

define Package/cryptodev-headers
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Linux cryptodev userspace API
  PKGARCH:=all
endef

define Package/cryptodev-config
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Load the cryptodev module on amd64
  DEPENDS:=@NATIVE_AMD64_KERNEL +kmod-cryptodev
  PKGARCH:=all
endef

define Build/Configure
endef

define Build/Compile
endef

define Package/cryptodev-headers/install
	$(INSTALL_DIR) $(1)/usr/include/crypto
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/crypto/cryptodev.h $(1)/usr/include/crypto/
endef

# Keep the previous AutoLoad and MODPARAMS policy for the systemd loader.
define Package/cryptodev-config/install
	$(INSTALL_DIR) $(1)/usr/lib/modules-load.d $(1)/usr/lib/modprobe.d
	echo cryptodev > $(1)/usr/lib/modules-load.d/cryptodev.conf
	echo 'options cryptodev cryptodev_verbosity=-1' > $(1)/usr/lib/modprobe.d/cryptodev.conf
endef

$(eval $(call BuildPackage,cryptodev-headers))
$(eval $(call BuildPackage,cryptodev-config))
