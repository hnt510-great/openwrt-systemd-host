include $(TOPDIR)/rules.mk

PKG_NAME:=xcb-proto
PKG_VERSION:=1.17.0
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://xcb.freedesktop.org/dist/
PKG_HASH:=2c1bacd2110f4799f74de6ebb714b94cf6f80fb112316b1219480fd22562148c

PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=COPYING
PKG_INSTALL:=1
include $(INCLUDE_DIR)/package.mk

NATIVE_TOOL_DEPENDS:=util-macros python3

define Package/xcb-proto
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=XCB protocol XML and Python generator
  PKGARCH:=all
  DEPENDS:=+python3
endef

define Package/xcb-proto/install
	$(INSTALL_DIR) $(1)/usr/share $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/share/{xcb,pkgconfig} $(1)/usr/share/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/python* $(1)/usr/lib/
endef

$(eval $(call BuildPackage,xcb-proto))
