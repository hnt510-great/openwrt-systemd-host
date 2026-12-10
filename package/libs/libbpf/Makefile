#
# Copyright (C) 2020-2024 Tony Ambardar <itugrok@yahoo.com>
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=libbpf
PKG_VERSION:=1.8.0
PKG_RELEASE:=1

PKG_SOURCE_URL:=https://github.com/libbpf/libbpf
PKG_MIRROR_HASH:=35da9d3914234b82f80dd4da55325631ac9f3243b726b3a1c3e9437e716a33f0
PKG_SOURCE_PROTO:=git
PKG_SOURCE_VERSION:=v$(PKG_VERSION)
PKG_ABI_VERSION:=$(firstword $(subst .,$(space),$(PKG_VERSION)))

PKG_MAINTAINER:=Tony Ambardar <itugrok@yahoo.com>
PKG_CPE_ID:=cpe:/a:libbpf_project:libbpf

PKG_BUILD_FLAGS:=no-mips16 no-gc-sections no-lto
PKG_BUILD_PARALLEL:=1
PKG_INSTALL:=1

include $(INCLUDE_DIR)/package.mk

define Package/libbpf
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=libbpf - eBPF helper library
  LICENSE:=LGPL-2.1 OR BSD-2-Clause
  ABI_VERSION:=$(PKG_ABI_VERSION)
  URL:=https://www.kernel.org
  DEPENDS:=+libelf +zlib
endef

define Package/libbpf/description
  libbpf is a library for loading eBPF programs and reading and manipulating eBPF objects from user-space.
endef

define Package/libbpf-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=libbpf - eBPF helper library (development files)
  LICENSE:=LGPL-2.1 OR BSD-2-Clause
  URL:=https://www.kernel.org
  DEPENDS:=+libbpf +elfutils-dev +zlib-dev
endef

NATIVE_DEV_DEPENDS:=elfutils-dev zlib-dev

NATIVE_MAKE_FLAGS := \
	-C src \
	PREFIX=/usr \
	LIBSUBDIR=lib \
	$(if $(findstring c,$(OPENWRT_VERBOSE)),V=1,V='')

NATIVE_MAKE_INSTALL_FLAGS := \
	-C src \
	PREFIX=/usr \
	LIBSUBDIR=lib

define Build/Configure
endef

define Package/libbpf/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libbpf.so.* $(1)/usr/lib/
endef

define Package/libbpf-dev/install
	$(INSTALL_DIR) $(1)/usr/include/bpf $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/bpf/*.h $(1)/usr/include/bpf/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libbpf.so $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/libbpf.pc $(1)/usr/lib/pkgconfig/
endef

$(eval $(call BuildPackage,libbpf))
$(eval $(call BuildPackage,libbpf-dev))
