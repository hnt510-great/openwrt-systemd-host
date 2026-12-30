#
# Copyright (C) 2006-2014 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=lua
PKG_VERSION:=5.3.5
PKG_RELEASE:=6

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://www.lua.org/ftp/ \
	https://www.tecgraf.puc-rio.br/lua/ftp/
PKG_HASH:=0c2eed3f960446e1a3e4b9a1ca2f3ff893b6ce41942cf54d5dd59ab4b3b058ac
PKG_BUILD_PARALLEL:=1

PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=COPYRIGHT
PKG_CPE_ID:=cpe:/a:lua:lua

include $(INCLUDE_DIR)/package.mk

define Package/lua5.3/Default
  SUBMENU:=Lua
  SECTION:=lang
  CATEGORY:=Languages
  TITLE:=Lua programming language (version 5.3)
  URL:=https://www.lua.org/
  MAINTAINER:=
endef

define Package/lua5.3/Default/description
  Lua is a powerful, efficient, lightweight, embeddable scripting language. It
  supports procedural programming, object-oriented programming, functional
  programming, data-driven programming, and data description.
endef

define Package/liblua5.3
$(call Package/lua5.3/Default)
  SUBMENU:=
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE+= (libraries)
  ABI_VERSION:=5.3
endef

define Package/liblua5.3/description
$(call Package/lua5.3/Default/description)
 This package contains the Lua shared libraries, needed by other programs.
endef

define Package/lua5.3
$(call Package/lua5.3/Default)
  DEPENDS:=+liblua5.3
  TITLE+= (interpreter)
endef

define Package/lua5.3/description
$(call Package/lua5.3/Default/description)
  This package contains the Lua language interpreter.
endef

define Package/luac5.3
$(call Package/lua5.3/Default)
  DEPENDS:=+liblua5.3
  TITLE+= (compiler)
endef

define Package/luac5.3/description
$(call Package/lua5.3/Default/description)
  This package contains the Lua language compiler.
endef

NATIVE_EXTRA_CFLAGS += -DLUA_USE_LINUX -fPIC -std=gnu99
NATIVE_MAKE_FLAGS += INSTALL_ROOT=/usr PKG_VERSION=$(PKG_VERSION)

define Build/Compile
	+$(NATIVE_PKG_RUN) $(if $(MAKE_JOBSERVER),--jobserver-auth="$(MAKE_JOBSERVER)") --script \
		'make $(NATIVE_MAKE_JOB_ARG) $(NATIVE_MAKE_FLAGS) CFLAGS="$$$${CPPFLAGS-} $$$${CFLAGS-}" MYLDFLAGS="$$$${LDFLAGS-}" linux'
endef

define Build/Install
	$(NATIVE_PKG_RUN) -- make INSTALL_TOP=/work/destdir/usr install
endef

define Package/liblua5.3-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=liblua5.3 development files
  DEPENDS:=+liblua5.3
endef

define Package/liblua5.3-dev/install
	$(INSTALL_DIR) $(1)/usr/include/lua5.3 $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/include/lua5.3/lua{,lib,conf}.h $(1)/usr/include/lua5.3/
	$(CP) $(PKG_INSTALL_DIR)/usr/include/lua5.3/lua.hpp $(1)/usr/include/lua5.3/
	$(CP) $(PKG_INSTALL_DIR)/usr/include/lua5.3/lauxlib.h $(1)/usr/include/lua5.3/
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/liblua5.3.{a,so} $(1)/usr/lib/
	$(LN) liblua5.3.so.0.0.0 $(1)/usr/lib/liblualib5.3.so
endef

define Package/liblua5.3/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/liblua5.3.so.* $(1)/usr/lib/
endef

define Package/lua5.3/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/lua5.3 $(1)/usr/bin/
endef

define Package/luac5.3/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/luac5.3 $(1)/usr/bin/
endef

$(eval $(call BuildPackage,liblua5.3))
$(eval $(call BuildPackage,liblua5.3-dev))
$(eval $(call BuildPackage,lua5.3))
$(eval $(call BuildPackage,luac5.3))
