#
# This is free software, licensed under the GNU General Public License v2.
# See /LICENSE for more information.
#

include $(TOPDIR)/rules.mk

PKG_NAME:=libsemanage
PKG_VERSION:=3.12.1
PKG_RELEASE:=1

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://github.com/SELinuxProject/selinux/releases/download/v$(PKG_VERSION)
PKG_HASH:=fa4ea501fa56490c67717997dfe06ae5184a5f9841a85cf46b0dea1d19ad9a89
PKG_MAINTAINER:=Thomas Petazzoni <thomas.petazzoni@bootlin.com>
PKG_LICENSE:=LGPL-2.1-or-later
PKG_LICENSE_FILES:=LICENSE
PKG_CPE_ID:=cpe:/a:selinuxproject:libsemanage

NATIVE_DEV_DEPENDS:=libsepol-dev libselinux-dev libaudit-dev libbz2-dev
NATIVE_TOOL_DEPENDS:=flex bison
PKG_INSTALL:=1

include $(INCLUDE_DIR)/package.mk

define Package/libsemanage
  SECTION:=libs
  DEPENDS:=+libaudit +libselinux +libbz2
  CATEGORY:=Libraries
  TITLE:=SELinux policy management library
  URL:=https://selinuxproject.github.io/
endef

define Package/libsemanage/description
	libsemanage is the policy management library. It uses
	libsepol for binary policy manipulation and libselinux for
	interacting with the SELinux system. It also exec's helper
	programs for loading policy and for checking whether the
	file_contexts configuration is valid (load_policy and
	setfiles from policycoreutils) presently, although this may
	change at least for the bootstrapping case (for rpm).
endef #'

NATIVE_MAKE_FLAGS:=PREFIX=/usr SHLIBDIR=/usr/lib OS=Linux
NATIVE_MAKE_INSTALL_FLAGS:=$(NATIVE_MAKE_FLAGS)

define Package/libsemanage-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=libsemanage development files
  DEPENDS:=+libsemanage +libsepol-dev +libselinux-dev +libaudit-dev +libbz2-dev
endef

define Package/libsemanage-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libsemanage.{a,so} $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/libsemanage.pc $(1)/usr/lib/pkgconfig/
endef

define Package/libsemanage/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libsemanage.so.* $(1)/usr/lib/
endef

$(eval $(call BuildPackage,libsemanage))
$(eval $(call BuildPackage,libsemanage-dev))
