include $(TOPDIR)/rules.mk

PKG_NAME:=xdg-utils
PKG_VERSION:=1.2.1
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-v$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://gitlab.freedesktop.org/xdg/xdg-utils/-/archive/v$(PKG_VERSION)/
PKG_HASH:=f6b648c064464c2636884c05746e80428110a576f8daacf46ef2e554dcfdae75
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-v$(PKG_VERSION)
PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=LICENSE
NATIVE_TOOL_DEPENDS:=python3 gawk sed

include $(INCLUDE_DIR)/package.mk

XDG_SCRIPTS:=xdg-desktop-menu xdg-desktop-icon xdg-mime xdg-icon-resource \
	xdg-open xdg-email xdg-screensaver xdg-settings

define Package/xdg-utils
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Desktop integration and URL handling tools
  URL:=https://gitlab.freedesktop.org/xdg/xdg-utils
  PKGARCH:=all
  DEPENDS:=+gio +desktop-file-utils +shared-mime-info +file +gawk +grep +sed +which +coreutils
endef

define Build/Prepare
	$(call Build/Prepare/Default)
	$(CP) ./files/help-text.py $(PKG_BUILD_DIR)/scripts/
endef

define Build/Configure
endef

define Build/Compile
	$(NATIVE_PKG_RUN) -- python3 scripts/help-text.py $(XDG_SCRIPTS)
	$(NATIVE_PKG_RUN) -- make -C scripts -f Makefile.in $(XDG_SCRIPTS)
endef

define Package/xdg-utils/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(addprefix $(PKG_BUILD_DIR)/scripts/,$(XDG_SCRIPTS)) $(1)/usr/bin/
endef

$(eval $(call BuildPackage,xdg-utils))
