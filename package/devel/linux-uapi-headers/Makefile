# SPDX-License-Identifier: GPL-2.0-only
#
# Linux kernel UAPI headers package for native userspace builds.

include $(TOPDIR)/rules.mk

# Shared by libc bootstrap and userspace. Bump independently of the boot kernel.
PKG_NAME:=linux-uapi-headers
PKG_VERSION:=7.4
PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),1)

PKG_SOURCE:=linux-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=@KERNEL/linux/kernel/v$(firstword $(subst ., ,$(PKG_VERSION))).x
PKG_HASH:=59e4a4492710120c2bbbb4308a230137d40e5c3addfda656ef443153f02c5db6

PKG_LICENSE:=GPL-2.0-only
PKG_LICENSE_FILES:=COPYING

PKG_BUILD_DIR:=$(BUILD_DIR)/linux-$(PKG_VERSION)

include $(INCLUDE_DIR)/package.mk

PKG_DEFAULT_DEPENDS:=

define Package/linux-uapi-headers
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Linux kernel UAPI headers
  URL:=https://www.kernel.org/
endef

define Package/linux-uapi-headers/description
  Sanitized Linux $(PKG_VERSION) userspace API (UAPI) kernel headers for x86_64.
endef

define Build/Configure
	:
endef

define Build/Compile
	$(NATIVE_PKG_RUN) --script 'make -j$(NATIVE_JOBS) ARCH=x86 HOSTCC=gcc headers && find usr/include -type f ! -name "*.h" -delete && mkdir -p /work/destdir/usr/include && cp -a usr/include/. /work/destdir/usr/include/ && find /work/destdir/usr/include -type d -exec chmod 0755 {} + && find /work/destdir/usr/include -type f -exec chmod 0644 {} +'
endef

define Build/Install
	:
endef

define Package/linux-uapi-headers/install
	$(INSTALL_DIR) $(1)/usr/include
	$(CP) $(PKG_INSTALL_DIR)/usr/include/* $(1)/usr/include/
	find $(1)/usr/include \( -name '.install' -o -name '..install.cmd' \) -delete
endef

$(eval $(call BuildPackage,linux-uapi-headers))
