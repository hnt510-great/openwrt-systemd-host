include $(TOPDIR)/rules.mk

PKG_NAME:=blueprint-compiler
PKG_VERSION:=0.20.4
PKG_RELEASE:=1
PKG_SOURCE:=blueprint-compiler-0.20.4.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/blueprint-compiler/0.20/
PKG_HASH:=1f1ecc84bcd698902d422f7de83d39229a209dd3016f6d2c3b0ed0ab123f6891
PKG_LICENSE:=LGPL-3.0-or-later
PKG_INSTALL:=1
NATIVE_TOOL_DEPENDS:=python3

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk

MESON_ARGS += -Ddocs=false

define Package/blueprint-compiler
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Blueprint UI compiler
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +python3 +python3-gobject
endef

define Package/blueprint-compiler/install
	$(CP) $(PKG_INSTALL_DIR)/usr $(1)/
endef

$(eval $(call BuildPackage,blueprint-compiler))
