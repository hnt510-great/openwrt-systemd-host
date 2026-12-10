include $(TOPDIR)/rules.mk

PKG_NAME:=missing-macros
PKG_VERSION:=12
PKG_RELEASE:=1

PKG_SKIP_DOWNLOAD:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/missing-macros
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=OpenWrt missing autotools macros and doc stubs
endef

define Package/missing-macros/description
  Installs auxiliary aclocal macros and minimal help2man/makeinfo stubs
  reused from tools/missing-macros/src for native builds.
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	$(CP) $(TOPDIR)/tools/missing-macros/src/* $(PKG_BUILD_DIR)/
endef

define Build/Configure
endef

define Build/Compile
endef

define Package/missing-macros/install
	$(INSTALL_DIR) $(1)/usr/share/aclocal $(1)/usr/bin
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/m4/*.m4 $(1)/usr/share/aclocal/
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/bin/* $(1)/usr/bin/
	$(LN) makeinfo $(1)/usr/bin/texi2any
	$(LN) makeinfo $(1)/usr/bin/texi2pdf
	$(LN) makeinfo $(1)/usr/bin/texi2dvi
	$(LN) makeinfo $(1)/usr/bin/pdftexi2dvi
	$(LN) makeinfo $(1)/usr/bin/texi2html
endef

$(eval $(call BuildPackage,missing-macros))
