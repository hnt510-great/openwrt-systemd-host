#
# Copyright (C) 2011-2013 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=perf
PKG_RELEASE:=9

PKG_BUILD_FLAGS:=no-mips16 no-lto
PKG_BUILD_PARALLEL:=1
PKG_MAINTAINER:=Felix Fietkau <nbd@nbd.name>
PKG_FLAGS:=nonshared

NATIVE_DEV_DEPENDS:=elfutils-dev libtraceevent-dev zlib-dev PACKAGE_libunwind:libunwind-dev \
	PACKAGE_libunwind:liblzma-dev
NATIVE_TOOL_DEPENDS:=flex bison python3 perl
LINUX_TOOLS_FILES:=Makefile arch/x86 include scripts tools
include $(TOPDIR)/package/devel/linux-tools.mk

include $(INCLUDE_DIR)/package.mk

define Package/perf
  SECTION:=devel
  CATEGORY:=Development
  DEPENDS:= +libelf +libdw +zlib +libstdcpp +libtraceevent +libpthread +librt +objdump \
	    +PACKAGE_libunwind:libunwind +PACKAGE_libunwind:liblzma @!IN_SDK @KERNEL_PERF_EVENTS
  TITLE:=Linux performance monitoring tool
  VERSION:=$(PKG_VERSION)-r$(PKG_RELEASE)
  URL:=https://www.kernel.org
endef

define Package/perf/description
  perf is the Linux performance monitoring tool
endef

NATIVE_MAKE_FLAGS += -C tools/perf -f Makefile.perf \
	ARCH=x86 \
	NO_LIBPERL=1 \
	NO_LIBPYTHON=1 \
	NO_NEWT=1 \
	NO_LZMA=1 \
	NO_BACKTRACE=1 \
	NO_LIBNUMA=1 \
	NO_SLANG=1 \
	NO_GTK2=1 \
	NO_LIBAUDIT=1 \
	NO_LIBCRYPTO=1 \
	$(if $(CONFIG_PACKAGE_libunwind),LIBUNWIND=1,NO_LIBUNWIND=1) \
	NO_LIBZSTD=1 \
	NO_LIBCAP=1 \
	NO_JEVENTS=1 \
	NO_SHELLCHECK=1 \
	NO_RUST=1 \
	BUILD_BPF_SKEL= \
	WERROR=0 \
	prefix=/usr

define Build/Compile
	+$(NATIVE_PKG_RUN) $(if $(MAKE_JOBSERVER),--jobserver-auth="$(MAKE_JOBSERVER)") --script \
		'make $(NATIVE_MAKE_JOB_ARG) $(NATIVE_MAKE_FLAGS) EXTRA_CFLAGS="$$$${CPPFLAGS-} $$$${CFLAGS-}"'
endef

define Package/perf/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/tools/perf/perf $(1)/usr/bin/
endef

$(eval $(call BuildPackage,perf))
