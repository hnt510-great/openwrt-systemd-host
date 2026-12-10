# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=native-libs-dev
PKG_VERSION:=1
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/native-libs-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Common library headers for native C/C++ development
  DEPENDS:=+zlib-dev +libzstd-dev +libopenssl-dev +libpcre2-dev +libncurses-dev 	+libreadline-dev +libxml2-dev +libsqlite3-dev +util-linux-dev +elfutils-dev 	+libcap-dev +libacl-dev +libattr-dev +libffi-dev +libexpat-dev +libgmp-dev 	+libmpfr-dev +libmpc-dev +libbz2-dev +liblzma-dev +liblz4-dev +libbsd-dev 	+libmd-dev +libunistring-dev +libmagic-dev +libgdbm-dev +libcrypt-compat-dev 	+libltdl-dev +flex-dev +perl-dev +python3-dev
endef

define Package/native-libs-dev/description
  Selects development headers, linker names and build metadata packaged
  by the common native libraries and language runtimes.
endef

define Build/Compile
endef

define Package/native-libs-dev/install
	:
endef

$(eval $(call BuildPackage,native-libs-dev))
