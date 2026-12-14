include $(TOPDIR)/rules.mk

PKG_NAME:=missing-macros
PKG_VERSION:=12
PKG_RELEASE:=2

PKG_SKIP_DOWNLOAD:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/missing-macros
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Supplementary Autoconf macros
endef

define Package/missing-macros/description
  Installs supplementary feature checks for native Autoconf builds.
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	$(CP) $(TOPDIR)/tools/missing-macros/src/m4 $(PKG_BUILD_DIR)/
endef

define Build/Configure
endef

define Build/Compile
endef

define Package/missing-macros/install
	$(INSTALL_DIR) $(1)/usr/share/aclocal
	$(INSTALL_DATA) $(addprefix $(PKG_BUILD_DIR)/m4/,$(addsuffix .m4,as-ac-expand as-compiler-flag as-unaligned-access as-version dnet glibc2 glibc21 intdiv0 intmax inttypes-pri mfx_acc mfx_cppflags mfx_limits uintmax_t va_copy)) $(1)/usr/share/aclocal/
endef

$(eval $(call BuildPackage,missing-macros))
