include $(TOPDIR)/rules.mk

PKG_NAME:=gnulib-l10n
PKG_CPE_ID:=cpe:/a:gnu:$(PKG_NAME)
PKG_VERSION:=20241231

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=@GNU/gnulib
PKG_HASH:=155752ba6796aa294cde87c2bf0e771a5891eeeacb131345be0e080a3ec0ceea

PKG_INSTALL:=1
NATIVE_TOOL_DEPENDS:=gettext-tools
include $(INCLUDE_DIR)/package.mk

define Package/gnulib-l10n
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=GNU Gnulib localization translation files
  URL:=https://www.gnu.org/software/gnulib/
endef

define Package/gnulib-l10n/description
 Localizations (translations) of messages for GNU gnulib code.
endef

NATIVE_CONFIGURE_NLS:=--enable-nls
NATIVE_CONFIGURE_ARGS += --localedir=/usr/share/locale

define Package/gnulib-l10n/install
	$(INSTALL_DIR) $(1)/usr/share
	$(CP) $(PKG_INSTALL_DIR)/usr/share/locale $(1)/usr/share/
endef

$(eval $(call BuildPackage,gnulib-l10n))
