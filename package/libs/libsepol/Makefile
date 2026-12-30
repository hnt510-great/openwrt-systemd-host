#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=libsepol
PKG_VERSION:=3.12.1
PKG_RELEASE:=1

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://github.com/SELinuxProject/selinux/releases/download/v$(PKG_VERSION)
PKG_HASH:=cbbbf484ae5f1f8c7ece2b044bf0122e9502684eb4a061f52a8ca2b49e402e63
PKG_LICENSE:=LGPL-2.1-or-later BSD-2-Clause
PKG_LICENSE_FILES:=LICENSE
PKG_MAINTAINER:=Thomas Petazzoni <thomas.petazzoni@bootlin.com>
PKG_CPE_ID:=cpe:/a:selinuxproject:libsepol

PKG_BUILD_FLAGS:=no-lto

PKG_BUILD_PARALLEL:=1

NATIVE_TOOL_DEPENDS:=flex bison
PKG_INSTALL:=1

include $(INCLUDE_DIR)/package.mk

define Package/libsepol
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=SELinux binary policy manipulation library
  URL:=https://selinuxproject.github.io/
endef

define Package/libsepol/description
	Libsepol is the binary policy manipulation library. It doesn't
	depend upon or use any of the other SELinux components.
endef

define Package/chkcon
  SECTION:=utils
  CATEGORY:=Utilities
  DEPENDS:=+libsepol
  TITLE:=libsepol chkcon security context validation tool
  URL:=https://selinuxproject.github.io/
endef

define Package/chkcon/description
	chkcon - determine if a security context is valid for a given binary policy
endef

NATIVE_MAKE_FLAGS:=PREFIX=/usr SHLIBDIR=/usr/lib OS=Linux
NATIVE_MAKE_INSTALL_FLAGS:=$(NATIVE_MAKE_FLAGS)

define Package/libsepol-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=libsepol development files
  DEPENDS:=+libsepol
endef

define Package/libsepol-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libsepol.{a,so} $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/libsepol.pc $(1)/usr/lib/pkgconfig/
endef

define Package/libsepol/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libsepol.so.* $(1)/usr/lib/
endef

define Package/chkcon/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/chkcon $(1)/usr/bin/
endef

$(eval $(call BuildPackage,libsepol))
$(eval $(call BuildPackage,libsepol-dev))
$(eval $(call BuildPackage,chkcon))
