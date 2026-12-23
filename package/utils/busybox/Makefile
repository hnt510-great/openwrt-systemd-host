# SPDX-License-Identifier: GPL-2.0-or-later
#
# Copyright (C) 2006-2021 OpenWrt.org

include $(TOPDIR)/rules.mk

PKG_NAME:=busybox
PKG_VERSION:=1.38.0
PKG_RELEASE:=5
PKG_FLAGS:=essential

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.bz2
PKG_SOURCE_URL:=https://www.busybox.net/downloads \
		https://sources.buildroot.net/$(PKG_NAME)
PKG_HASH:=34f9ea6ff8636f2c9241153b9114eefa9e65674a45318ae1ef95bb5f31c53bb2

PKG_BUILD_PARALLEL:=1
PKG_BUILD_FLAGS:=lto
ifeq ($(CONFIG_SOFT_FLOAT),)
  PKG_BUILD_FLAGS+=no-mips16
endif

PKG_CHECK_FORMAT_SECURITY:=0

PKG_LICENSE:=GPL-2.0
PKG_LICENSE_FILES:=LICENSE archival/libarchive/bz/LICENSE
PKG_CPE_ID:=cpe:/a:busybox:busybox

BUSYBOX_SYM=$(if $(CONFIG_BUSYBOX_CUSTOM),CONFIG,DEFAULT)
BUSYBOX_IF_ENABLED=$(if $(CONFIG_BUSYBOX_$(BUSYBOX_SYM)_$(1)),$(2))

ifneq ($(CONFIG_BUSYBOX_$(BUSYBOX_SYM)_FEATURE_SUID),)
  PKG_FILE_MODES:=/bin/busybox:root:root:4755
endif

include $(INCLUDE_DIR)/package.mk

PKG_CONFIG_DEPENDS:=CONFIG_OPENWRT_SYSTEMD

ifeq ($(DUMP),)
  STAMP_CONFIGURED:=$(strip $(STAMP_CONFIGURED))_$(shell grep '^CONFIG_BUSYBOX_' $(DOTCONFIG) | $(MKHASH) md5)
endif

# All files provided by busybox will serve as fallback alternatives by opkg.
# There should be no need to enumerate ALTERNATIVES entries here
define Package/busybox/Default
  SECTION:=base
  CATEGORY:=Base system
  MAINTAINER:=Felix Fietkau <nbd@nbd.name>
  TITLE:=Core utilities for embedded Linux
  URL:=https://busybox.net/
  DEPENDS:= +USE_GLIBC:libcrypt-compat +(BUSYBOX_CONFIG_PAM||BUSYBOX_DEFAULT_PAM):libpam +BUSYBOX_CONFIG_NTPD:jsonfilter +(USE_GLIBC&&BUSYBOX_CONFIG_FEATURE_MOUNT_NFS)||(USE_GLIBC&&BUSYBOX_CONFIG_FEATURE_INETD_RPC):libtirpc
  USERID:=ntp=123:ntp=123
endef

define Package/busybox
  $(call Package/busybox/Default)
  CONFLICTS:=busybox-selinux
  VARIANT:=default
  DEFAULT_VARIANT:=1
endef

define Package/busybox-selinux
  $(call Package/busybox/Default)
  TITLE += with SELinux support
  DEPENDS += +libselinux
  VARIANT:=selinux
  PROVIDES:=busybox
endef

define Package/busybox/description
 The Swiss Army Knife of embedded Linux.
 It slices, it dices, it makes Julian Fries.
endef

define Package/busybox/config
	source "$(SOURCE)/Config.in"
endef

ifneq ($(CONFIG_BUSYBOX_$(BUSYBOX_SYM)_FEATURE_SYSLOG)$(CONFIG_BUSYBOX_$(BUSYBOX_SYM)_FEATURE_SYSLOGD_CFG),)
define Package/busybox/conffiles/syslog
/etc/syslog.conf
endef
endif

ifneq ($(CONFIG_BUSYBOX_$(BUSYBOX_SYM)_CROND),)
define Package/busybox/conffiles/crond
/etc/crontabs/
endef
endif

define Package/busybox/conffiles
$(Package/busybox/conffiles/syslog)
$(Package/busybox/conffiles/crond)
endef

Package/busybox-selinux/conffiles = $(Package/busybox/conffiles)

ifndef CONFIG_USE_MUSL
LDLIBS:=m crypt
endif

LDLIBS += $(call BUSYBOX_IF_ENABLED,PAM,pam pam_misc pthread)

ifeq ($(CONFIG_USE_GLIBC),y)
  LDLIBS += $(call BUSYBOX_IF_ENABLED,NSLOOKUP,resolv)
endif

ifneq ($(CONFIG_BUSYBOX_$(BUSYBOX_SYM)_FEATURE_MOUNT_NFS)$(CONFIG_BUSYBOX_$(BUSYBOX_SYM)_FEATURE_INETD_RPC),)
ifndef CONFIG_USE_MUSL
  TARGET_CFLAGS += -I$(STAGING_DIR)/usr/include/tirpc
  LDLIBS += tirpc
endif
endif

ifeq ($(BUILD_VARIANT),selinux)
  LDLIBS += selinux sepol
endif

MAKE_VARS :=
MAKE_FLAGS += \
	EXTRA_CFLAGS="$(TARGET_CFLAGS) $(TARGET_CPPFLAGS)" \
	EXTRA_LDFLAGS="$(TARGET_LDFLAGS) $(TARGET_CFLAGS)" \
	LDLIBS="$(LDLIBS)" \
	LD="$(TARGET_CC)" \
	SKIP_STRIP=y
ifneq ($(findstring c,$(OPENWRT_VERBOSE)),)
  MAKE_FLAGS += V=1
endif

NATIVE_DEV_DEPENDS:=libpam-dev libcrypt-compat-dev

define Build/Configure
	rm -f $(PKG_BUILD_DIR)/.config
	touch $(PKG_BUILD_DIR)/.config
ifeq ($(DEVICE_TYPE),nas)
	echo "CONFIG_HDPARM=y" >> $(PKG_BUILD_DIR)/.config
endif
ifeq ($(BUILD_VARIANT),selinux)
	cat $(TOPDIR)/$(SOURCE)/selinux.config >> $(PKG_BUILD_DIR)/.config
endif
	grep 'CONFIG_BUSYBOX_$(BUSYBOX_SYM)' $(DOTCONFIG) | sed -e "s,\\(# \)\\?CONFIG_BUSYBOX_$(BUSYBOX_SYM)_\\(.*\\),\\1CONFIG_\\2,g" >> $(PKG_BUILD_DIR)/.config
	$(NATIVE_PKG_RUN) --script 'set +o pipefail; yes n | /usr/bin/make CC=gcc HOSTCC=gcc LD=gcc LDLIBS="$(LDLIBS)" SKIP_STRIP=y oldconfig'
endef

define Build/Compile
	+$(NATIVE_PKG_RUN) $(if $(MAKE_JOBSERVER),--jobserver-auth="$(MAKE_JOBSERVER)") --script \
		'/usr/bin/make $(NATIVE_MAKE_JOB_ARG) CC=gcc HOSTCC=gcc LD=gcc EXTRA_CFLAGS="$$$${CPPFLAGS-} $$$${CFLAGS-}" EXTRA_LDFLAGS="$$$${LDFLAGS-}" LDLIBS="$(LDLIBS)" SKIP_STRIP=y CONFIG_PREFIX=/work/destdir $(if $(findstring c,$(OPENWRT_VERBOSE)),V=1) all install'
endef

define Package/busybox/install
	$(INSTALL_DIR) $(1)/etc/init.d
	$(INSTALL_DIR) $(1)/usr/sbin
	$(CP) $(PKG_INSTALL_DIR)/* $(1)/
	$(INSTALL_DIR) $(1)/usr/lib/profile.d
	$(INSTALL_BIN) ./files/busybox-history-file.sh $(1)/usr/lib/profile.d
	$(INSTALL_DIR) $(1)/etc/uci-defaults
	$(INSTALL_DATA) ./files/busybox.defaults $(1)/etc/uci-defaults/50-busybox
	$(INSTALL_DIR) $(1)/lib/apk/commit_hooks.d
	$(INSTALL_BIN) ./files/10-alternatives.hook $(1)/lib/apk/commit_hooks.d/10-alternatives
ifneq ($(CONFIG_BUSYBOX_$(BUSYBOX_SYM)_FEATURE_SYSLOG)$(CONFIG_BUSYBOX_$(BUSYBOX_SYM)_FEATURE_SYSLOGD_CFG),)
	touch $(1)/etc/syslog.conf
endif
ifneq ($(CONFIG_BUSYBOX_$(BUSYBOX_SYM)_CROND),)
	$(INSTALL_DIR) $(1)/usr/libexec $(1)/etc/crontabs
	$(INSTALL_DATA) ./files/cron-config.sh $(1)/usr/libexec/cron-config.sh
	$(INSTALL_BIN) ./files/$(if $(CONFIG_OPENWRT_SYSTEMD),cron-native.init,cron) $(1)/etc/init.d/cron
	$(if $(CONFIG_OPENWRT_SYSTEMD),$(call Package/busybox/install-systemd-cron,$(1)))
endif
ifneq ($(CONFIG_BUSYBOX_$(BUSYBOX_SYM)_NTPD),)
	$(INSTALL_BIN) ./files/sysntpd $(1)/etc/init.d/sysntpd
	$(INSTALL_BIN) ./files/ntpd-hotplug $(1)/usr/sbin/ntpd-hotplug
	$(INSTALL_DIR) $(1)/etc/capabilities $(1)/usr/share/acl.d
	$(INSTALL_DATA) ./files/ntpd.capabilities $(1)/etc/capabilities/ntpd.json
	$(INSTALL_DATA) ./files/ntpd_acl.json $(1)/usr/share/acl.d/ntpd.json
endif
	-rm -rf $(1)/lib64
endef

define Package/busybox/install-systemd-cron
	$(INSTALL_DIR) $(1)/usr/lib/systemd/system $(1)/usr/libexec
	$(INSTALL_DATA) ./files/cron.service ./files/cron-config.path \
		./files/cron-reconfigure.service $(1)/usr/lib/systemd/system/
	$(INSTALL_BIN) ./files/cron-systemd ./files/cron-package $(1)/usr/libexec/
endef

define Package/busybox/postinst
#!/bin/sh
[ ! -x "$${IPKG_INSTROOT}/usr/libexec/cron-package" ] || "$${IPKG_INSTROOT}/usr/libexec/cron-package" postinst
endef

define Package/busybox/prerm
#!/bin/sh
[ ! -x "$${IPKG_INSTROOT}/usr/libexec/cron-package" ] || "$${IPKG_INSTROOT}/usr/libexec/cron-package" prerm
endef

Package/busybox-selinux/install = $(Package/busybox/install)
Package/busybox-selinux/postinst = $(Package/busybox/postinst)
Package/busybox-selinux/prerm = $(Package/busybox/prerm)

$(eval $(call BuildPackage,busybox))
$(eval $(call BuildPackage,busybox-selinux))
