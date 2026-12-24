#
# Copyright (C) 2010-2019 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#
include $(TOPDIR)/rules.mk

PKG_NAME:=elfutils
PKG_VERSION:=0.197
PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),2)

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.bz2
PKG_SOURCE_URL:=https://sourceware.org/$(PKG_NAME)/ftp/$(PKG_VERSION) \
                https://mirrors.kernel.org/sourceware/$(PKG_NAME)/$(PKG_VERSION)
PKG_HASH:=1fdf525f22dcf796d99a99ba3ea00a1f7b1ae5421bc62e8443a708920b99b904

PKG_MAINTAINER:=Luiz Angelo Daros de Luca <luizluca@gmail.com>
PKG_LICENSE:=GPL-2.0-or-later OR LGPL-3.0-or-later
PKG_LICENSE_FILES:=COPYING COPYING-GPLV2 COPYING-LGPLV3
PKG_CPE_ID:=cpe:/a:elfutils_project:elfutils

PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
PKG_BUILD_DEPENDS:=bzip2 xz

include $(INCLUDE_DIR)/package.mk

define Package/elfutils/Default
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=ELF manipulation libraries
  URL:=https://fedorahosted.org/elfutils/
  ABI_VERSION:=1
endef

define Package/libasm
  $(call Package/elfutils/Default)
  TITLE+= (libasm)
  DEPENDS:=+libelf +libdw
endef

define Package/libdw
  $(call Package/elfutils/Default)
DEPENDS:=+libelf +libbz2 +liblzma +libzstd +zlib
  TITLE+= (libdw)
endef

define Package/libelf
  $(call Package/elfutils/Default)
DEPENDS:=+zlib +libbz2 +liblzma +libzstd
  TITLE+= (libelf)
endef

define Package/elfutils
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=ELF manipulation utilities (eu-*)
  URL:=https://sourceware.org/elfutils/
  DEPENDS:=+libelf +libdw +libasm
endef

define Package/elfutils-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for elfutils (libelf/libdw/libasm)
  URL:=https://sourceware.org/elfutils/
  DEPENDS:=+libelf +libdw +libasm +zlib-dev +libbz2-dev +liblzma-dev +libzstd-dev
  EXTRA_DEPENDS:=libelf1 (=$(PKG_VERSION)-r$(PKG_RELEASE)), libdw1 (=$(PKG_VERSION)-r$(PKG_RELEASE)), libasm1 (=$(PKG_VERSION)-r$(PKG_RELEASE))
endef

NATIVE_DEV_DEPENDS:=zlib-dev libbz2-dev liblzma-dev libzstd-dev
NATIVE_EXTRA_CFLAGS := \
	-D_GNU_SOURCE \
	-Wno-unused-result \
	-Wno-format-nonliteral \
	-Wno-error=use-after-free \
	-Wno-error=discarded-qualifiers
NATIVE_CONFIGURE_ARGS += \
	--program-prefix=eu- \
	--enable-shared \
	--disable-static \
	--disable-nls \
	--disable-debuginfod \
	--disable-libdebuginfod \
	--with-zlib \
	--with-bzlib \
	--with-lzma \
	--with-zstd
NATIVE_MAKE_FLAGS += \
	SUBDIRS='config lib libelf libcpu backends libebl libdwelf libdwfl libdwfl_stacktrace libdw libasm src'
NATIVE_MAKE_INSTALL_FLAGS += \
	SUBDIRS='config lib libelf libcpu backends libebl libdwelf libdwfl libdwfl_stacktrace libdw libasm src'

define Build/Configure
	# The release configure lacks the cross-build NLS substitution.
	$(SED) 's/ @intl_LDFLAGS@//' $(PKG_BUILD_DIR)/config/libelf.pc.in
	touch $(PKG_BUILD_DIR)/Makefile.in $(PKG_BUILD_DIR)/configure
	$(call Build/Configure/Default,)
endef

define Package/elfutils/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/eu-* $(1)/usr/bin/
endef

define Package/elfutils-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/* $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/lib{asm,dw,elf}.so $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/lib{elf,dw}.pc $(1)/usr/lib/pkgconfig/
endef

ifeq ($(CONFIG_BUILD_NLS),y)
TARGET_LDFLAGS += -lintl
else
CONFIGURE_ARGS += --disable-nls
endif

CONFIGURE_ARGS += \
	--program-prefix=eu- \
	--disable-debuginfod \
	--disable-libdebuginfod \
	--without-bzlib \
	--without-lzma \
	--without-zstd

CONFIGURE_VARS += \
	ac_cv_search__obstack_free=yes

TARGET_CFLAGS += \
	-D_GNU_SOURCE \
	-Wno-unused-result \
	-Wno-format-nonliteral \
	-Wno-error=use-after-free \
	-Wno-error=discarded-qualifiers

TARGET_LDFLAGS += $(FPIC)

define Package/libasm/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libasm{-*.so,*.so.*} $(1)/usr/lib/
endef

define Package/libdw/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libdw{-*.so,*.so.*} $(1)/usr/lib/
endef

define Package/libelf/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libelf{-*.so,*.so.*} $(1)/usr/lib/
endef

# these lines need to be ordered by dependency because of ABI versioning
$(eval $(call BuildPackage,libelf))
$(eval $(call BuildPackage,libdw))
$(eval $(call BuildPackage,libasm))
$(eval $(call BuildPackage,elfutils))
$(eval $(call BuildPackage,elfutils-dev))
