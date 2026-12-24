include $(TOPDIR)/rules.mk

PKG_NAME:=passt
PKG_VERSION:=2026.12.23
PKG_RELEASE:=1
PKG_SOURCE_VERSION:=2026_12_23.4f22a85

PKG_SOURCE:=$(PKG_NAME)-$(PKG_SOURCE_VERSION).tar.xz
PKG_SOURCE_URL:=https://passt.top/passt/snapshot/
PKG_HASH:=2698ffd31210ebb101cfcae26b548b1de7f0876fc1c9b3926ccfd8c7d4624362
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-$(PKG_SOURCE_VERSION)
PKG_LICENSE:=GPL-2.0-or-later BSD-3-Clause
PKG_LICENSE_FILES:=LICENSES/GPL-2.0-or-later.txt LICENSES/BSD-3-Clause.txt
PKG_BUILD_PARALLEL:=1

include $(INCLUDE_DIR)/package.mk

define Package/passt
  SECTION:=net
  CATEGORY:=Network
  TITLE:=Unprivileged socket networking for containers and VMs
  DEPENDS:=@x86_64
  URL:=https://passt.top/
endef

# The x86_64 target uses 4 KiB pages. Retain the native build hardening flags.
NATIVE_MAKE_FLAGS += VERSION=$(PKG_SOURCE_VERSION) PAGE_SIZE=4096 FORTIFY_FLAG=
NATIVE_EXTRA_CFLAGS += -std=gnu11

define Build/Compile
	$(call Build/Compile/Default,passt $(if $(CONFIG_x86_64),passt.avx2))
endef

define Package/passt/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/passt $(1)/usr/bin/
	$(LN) passt $(1)/usr/bin/pasta
ifeq ($(CONFIG_x86_64),y)
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/passt.avx2 $(1)/usr/bin/
	$(LN) passt.avx2 $(1)/usr/bin/pasta.avx2
endif
endef

$(eval $(call BuildPackage,passt))
