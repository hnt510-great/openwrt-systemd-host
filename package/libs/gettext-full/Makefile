#
# Copyright (C) 2006-2015 OpenWrt.org
#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=gettext-full
PKG_VERSION:=1.0
PKG_RELEASE:=1
PKG_BUILD_DEPENDS:=libunistring libxml2 attr acl ncurses
PATCH_DIR:=$(CURDIR)/patches-native

PKG_SOURCE:=gettext-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=@GNU/gettext
PKG_HASH:=71132a3fb71e68245b8f2ac4e9e97137d3e5c02f415636eb508ae607bc01add7
PKG_BUILD_DIR:=$(BUILD_DIR)/gettext-$(PKG_VERSION)

PKG_MAINTAINER:=
PKG_LICENSE:=LGPL-2.1-or-later
PKG_LICENSE_FILES:=gettext-runtime/intl/COPYING.LIB
PKG_CPE_ID:=cpe:/a:gnu:gettext

PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1

include $(INCLUDE_DIR)/package.mk

define Package/libintl-full
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=GNU Internationalization library
  DEPENDS:=+libunistring +libxml2
  URL:=https://www.gnu.org/software/gettext/
  ABI_VERSION:=8
endef

define Package/gettext-tools
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=GNU gettext native translation tools
  DEPENDS:=+libunistring +libxml2 +libattr +libacl +libncurses +libstdcpp +tar +xz +gzip
  URL:=https://www.gnu.org/software/gettext/
endef

NATIVE_DEV_DEPENDS:=libxml2-dev libunistring-dev libacl-dev libattr-dev libncurses-dev
NATIVE_CONFIGURE_ARGS:= \
	--prefix=/usr \
	--libdir=/usr/lib \
	--sysconfdir=/etc \
	--libexecdir=/usr/lib \
	--without-included-libintl \
	--enable-shared \
	--disable-static \
	--disable-rpath \
	--disable-java \
	--disable-csharp \
	--disable-d \
	--disable-modula2 \
	--disable-openmp \
	--disable-libasprintf \
	--without-emacs \
	--without-selinux \
	--with-libunistring-prefix=/usr \
	--with-libxml2-prefix=/usr

define Package/gettext-tools/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/usr/lib $(1)/usr/share/aclocal
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/* $(1)/usr/bin/
	[ -e "$(1)/usr/bin/gmsgfmt" ] || $(LN) msgfmt $(1)/usr/bin/gmsgfmt
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libgettextlib-*.so $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libgettextsrc-*.so $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libgettextpo.so.* $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libtextstyle.so.* $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/gettext $(1)/usr/lib/
	if [ -d "$(PKG_INSTALL_DIR)/usr/share/gettext" ]; then \
		$(CP) $(PKG_INSTALL_DIR)/usr/share/gettext $(1)/usr/share/; \
	fi
	if [ -d "$(PKG_INSTALL_DIR)/usr/share/gettext-$(PKG_VERSION)" ]; then \
		$(CP) $(PKG_INSTALL_DIR)/usr/share/gettext-$(PKG_VERSION) $(1)/usr/share/; \
	fi
	if [ -d "$(PKG_INSTALL_DIR)/usr/share/aclocal" ]; then \
		$(CP) $(PKG_INSTALL_DIR)/usr/share/aclocal/*.m4 $(1)/usr/share/aclocal/; \
	fi
endef

$(eval $(call BuildPackage,gettext-tools))
