include $(TOPDIR)/rules.mk

PKG_NAME:=ucode-mod-bpf
PKG_RELEASE:=2
PKG_LICENSE:=ISC
PKG_MAINTAINER:=Felix Fietkau <nbd@nbd.name>

include $(INCLUDE_DIR)/package.mk

NATIVE_DEV_DEPENDS:=libucode-dev libbpf-dev

define Package/ucode-mod-bpf
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=ucode eBPF module
  DEPENDS:=+libucode +libbpf
endef

define Package/ucode-mod-bpf/description
The bpf plugin provides functionality for loading and interacting with
eBPF modules.

It allows loading full modules and pinned maps/programs and supports
interacting with maps and attaching programs as tc classifiers.
endef

define Package/ucode-mod-bpf/install
	$(INSTALL_DIR) $(1)/usr/lib/ucode
	$(CP) $(PKG_BUILD_DIR)/bpf.so $(1)/usr/lib/ucode/
endef

define Build/Configure
endef

define Build/Compile
	$(NATIVE_PKG_RUN) --script 'exec gcc $$$${CPPFLAGS-} $$$$CFLAGS -fPIC \
		-Wall -ffunction-sections -Wl,--gc-sections -shared $$$$LDFLAGS \
		-o bpf.so bpf.c -lbpf -lucode'
endef

$(eval $(call BuildPackage,ucode-mod-bpf))
