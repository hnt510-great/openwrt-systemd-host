include $(TOPDIR)/rules.mk

PKG_NAME:=autoconf-archive
PKG_VERSION:=2023.02.20
PKG_RELEASE:=1

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=@GNU/autoconf-archive
PKG_HASH:=71d4048479ae28f1f5794619c3d72df9c01df49b1c628ef85fde37596dc31a33

PKG_LICENSE:=GPL-3.0-or-later
PKG_LICENSE_FILES:=COPYING COPYING.EXCEPTION

PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1

include $(INCLUDE_DIR)/package.mk

define Package/autoconf-archive
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=GNU Autoconf Archive macro collection
  URL:=https://www.gnu.org/software/autoconf-archive/
endef

define Package/autoconf-archive/description
  The GNU Autoconf Archive is a collection of freely reusable Autoconf macros.
endef

define Package/autoconf-archive/install
	$(INSTALL_DIR) $(1)/usr/share/aclocal
	$(CP) $(PKG_INSTALL_DIR)/usr/share/aclocal/*.m4 $(1)/usr/share/aclocal/
endef

$(eval $(call BuildPackage,autoconf-archive))
