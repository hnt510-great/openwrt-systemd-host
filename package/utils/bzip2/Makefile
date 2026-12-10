#
# Copyright (C) 2007-2008 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=bzip2
PKG_VERSION:=1.0.8
PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),1)

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://sourceware.org/pub/bzip2
PKG_HASH:=ab5a03176ee106d3f0fa90e381da478ddae405918153cca248e682cd0c4a2269

PKG_MAINTAINER:=Steven Barth <cyrus@openwrt.org>
PKG_LICENSE:=bzip2-1.0.8
PKG_LICENSE_FILES:=LICENSE
PKG_CPE_ID:=cpe:/a:bzip:bzip2

include $(INCLUDE_DIR)/package.mk

define Package/bzip2/Default
  SUBMENU:=Compression
  URL:=https://sourceware.org/bzip2/
endef

define Package/libbz2
$(call Package/bzip2/Default)
  SECTION:=libs
  CATEGORY:=Libraries
  DEPENDS:=
  TITLE:=bzip2 library.
  ABI_VERSION:=1.0
endef

define Package/libbz2/description
	bzip2 is a freely available, patent free, high-quality
	data compressor. This packages provides libbz2 library.
endef

define Package/bzip2
$(call Package/bzip2/Default)
  SECTION:=utils
  CATEGORY:=Utilities
  DEPENDS:=+libbz2
  TITLE:=bzip2 is a compression utility.
endef

define Package/libbz2-dev
$(call Package/bzip2/Default)
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  DEPENDS:=+libbz2
  EXTRA_DEPENDS:=libbz2-1.0 (=$(PKG_VERSION)-r$(PKG_RELEASE))
  TITLE:=Development files for libbz2
endef

define Build/Configure
endef

define Build/Compile
	+$(NATIVE_PKG_RUN) $(if $(MAKE_JOBSERVER),--jobserver-auth="$(MAKE_JOBSERVER)") --script ' \
		/usr/bin/make $(NATIVE_MAKE_JOB_ARG) -f Makefile-libbz2_so CC=gcc CFLAGS="$$$${CFLAGS} -fPIC -D_FILE_OFFSET_BITS=64" LDFLAGS="$$$${LDFLAGS}" all \
	'
endef

define Build/Install
endef

define Package/bzip2/description
	bzip2 is a freely available, patent free, high-quality
	data compressor. This package provides the binary.
endef

TARGET_CFLAGS += $(FPIC)
TARGET_LDFLAGS += $(FPIC)

CONFIGURE_ARGS += --prefix=/usr

MAKE_FLAGS += \
	-f Makefile-libbz2_so \
	CFLAGS="$(TARGET_CFLAGS) $(TARGET_CPPFLAGS)" \
	LDFLAGS="$(TARGET_LDFLAGS)" \
	all

define Package/libbz2/install
	$(INSTALL_DIR) $(1)/usr/lib/
	$(CP) $(PKG_BUILD_DIR)/libbz2.so.$(PKG_VERSION) $(1)/usr/lib/
	$(LN) libbz2.so.$(PKG_VERSION) $(1)/usr/lib/libbz2.so.1.0
endef

define Package/bzip2/install
	$(INSTALL_DIR) $(1)/usr/bin/
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/bzip2-shared $(1)/usr/bin/bzip2
	$(LN) bzip2 $(1)/usr/bin/bunzip2
	$(LN) bzip2 $(1)/usr/bin/bzcat
endef

define Package/libbz2-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/bzlib.h $(1)/usr/include/
	$(LN) libbz2.so.1.0 $(1)/usr/lib/libbz2.so
	printf 'prefix=/usr\nexec_prefix=/usr\nlibdir=/usr/lib\nincludedir=/usr/include\n\nName: bzip2\nDescription: High-quality data compressor library\nVersion: $(PKG_VERSION)\nLibs: -L/usr/lib -lbz2\nCflags: -I/usr/include\n' > $(1)/usr/lib/pkgconfig/bzip2.pc
endef

$(eval $(call BuildPackage,libbz2))
$(eval $(call BuildPackage,bzip2))
$(eval $(call BuildPackage,libbz2-dev))
