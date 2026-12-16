include $(TOPDIR)/rules.mk

PKG_NAME:=ubox
PKG_RELEASE:=3
PKG_CONFIG_DEPENDS:=CONFIG_OPENWRT_SYSTEMD

PKG_SOURCE_PROTO:=git
PKG_SOURCE_URL=$(PROJECT_GIT)/project/ubox.git
PKG_SOURCE_DATE:=2026-12-12
PKG_SOURCE_VERSION:=e3465c530454c6937ac468ab0d0cd9cfd0f5ad6f
PKG_MIRROR_HASH:=b8294df695c332f90ea805e6d1205bde7011fec072f306814644992276f48473
CMAKE_INSTALL:=1

PKG_LICENSE:=GPL-2.0
PKG_LICENSE_FILES:=

PKG_MAINTAINER:=John Crispin <john@phrozen.org>

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk

NATIVE_DEV_DEPENDS:=libubox-dev libubus-dev libuci-dev libudebug-dev libjson-c-dev OPENWRT_SYSTEMD:systemd-dev

CMAKE_OPTIONS += -DOPENWRT_SYSTEMD=$(if $(CONFIG_OPENWRT_SYSTEMD),ON,OFF)

define Package/ubox
  SECTION:=base
  CATEGORY:=Base system
  DEPENDS:=+libubox +ubusd +ubus +libubus +libuci
  TITLE:=OpenWrt system helper toolbox
endef

define Package/kmodloader-compat
  SECTION:=base
  CATEGORY:=Base system
  TITLE:=Legacy OpenWrt kernel module loader and boot rules
  DEFAULT:=m if NATIVE_AMD64_KERNEL,y if PACKAGE_ubox
  DEPENDS:=+libubox
  # The former owners must relinquish the loader and the VFAT boot rules together.
  EXTRA_DEPENDS:=ubox (>=2026.12.12~e3465c53-r3)$(if $(CONFIG_OPENWRT_SYSTEMD),$(comma) systemd-openwrt (>=4))
  ALTERNATIVES:=\
    100:/sbin/rmmod:/sbin/kmodloader \
    100:/sbin/insmod:/sbin/kmodloader \
    100:/sbin/lsmod:/sbin/kmodloader \
    100:/sbin/modinfo:/sbin/kmodloader \
    100:/sbin/modprobe:/sbin/kmodloader
endef

define Package/kmodloader-compat/conffiles
/etc/modules.conf
endef

define Package/getrandom
  SECTION:=base
  CATEGORY:=Base system
  TITLE:=OpenWrt getrandom system helper
endef

define Package/logd
  SECTION:=base
  CATEGORY:=Base system
  DEPENDS:=+libubox +libubus +libblobmsg-json +libudebug +OPENWRT_SYSTEMD:libsystemd
  TITLE:=OpenWrt system log implementation
  USERID:=logd=514:logd=514$(if $(CONFIG_OPENWRT_SYSTEMD),:systemd-journal=190)
  ALTERNATIVES:=200:/sbin/logread:/usr/libexec/logread-ubox
endef

define Package/getrandom/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/getrandom $(1)/usr/bin/
endef

define Package/ubox/install
	$(INSTALL_DIR) $(1)/sbin $(1)/lib
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/sbin/validate_data $(1)/sbin/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/libvalidate.so $(1)/lib
endef

define Package/kmodloader-compat/install
	$(INSTALL_DIR) $(1)/sbin $(1)/etc/init.d $(1)/usr/share/openwrt-kernel
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/sbin/kmodloader $(1)/sbin/
	$(INSTALL_DATA) ./files/compat/modules.conf $(1)/etc/modules.conf
	$(INSTALL_BIN) ./files/compat/kmodloader.init $(1)/etc/init.d/kmodloader
	echo 1 > $(1)/usr/share/openwrt-kernel/kmodloader-policy
ifeq ($(CONFIG_OPENWRT_SYSTEMD),y)
	$(INSTALL_DIR) $(1)/lib/preinit $(1)/etc/modules.d $(1)/etc/modules-boot.d
	$(INSTALL_DATA) ./files/compat/01-kmodloader $(1)/lib/preinit/
	$(INSTALL_DIR) $(1)/usr/lib/systemd/system/openwrt-installer@.service.d
	$(INSTALL_DATA) ./files/compat/10-kmodloader.conf $(1)/usr/lib/systemd/system/openwrt-installer@.service.d/
	printf 'nls_cp437\nnls_iso8859-1\n' > $(1)/etc/modules.d/25-systemd-boot-vfat-nls
	$(LN) ../modules.d/25-systemd-boot-vfat-nls $(1)/etc/modules-boot.d/
	$(INSTALL_DIR) $(1)/usr/lib/openwrt-kernel $(1)/usr/lib/apk/commit_hooks.d
	$(INSTALL_DATA) ./files/compat/legacy_modules.py $(1)/usr/lib/openwrt-kernel/
	$(INSTALL_BIN) ./files/compat/kernel-fallback.hook $(1)/usr/lib/apk/commit_hooks.d/14-kernel-fallback
	$(INSTALL_BIN) ./files/compat/modules.hook $(1)/usr/lib/apk/commit_hooks.d/25-legacy-modules
endif
endef

define Package/logd/install
	$(INSTALL_DIR) $(1)/sbin $(1)/usr/libexec/ $(1)/etc/init.d/ $(1)/usr/share/acl.d

	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/sbin/logd $(1)/sbin/
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/sbin/logread $(1)/usr/libexec/logread-ubox
	$(INSTALL_BIN) ./files/log.init $(1)/etc/init.d/log
	$(INSTALL_DATA) ./files/logd.json $(1)/usr/share/acl.d
ifneq ($(CONFIG_OPENWRT_SYSTEMD),)
	$(INSTALL_DIR) $(1)/usr/share/logd
	echo 'journal-reader-v1' > $(1)/usr/share/logd/journal-reader
endif
endef

$(eval $(call BuildPackage,ubox))
$(eval $(call BuildPackage,kmodloader-compat))
$(eval $(call BuildPackage,getrandom))
$(eval $(call BuildPackage,logd))
