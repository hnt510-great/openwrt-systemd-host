include $(TOPDIR)/rules.mk

PKG_NAME:=libva-utils
PKG_VERSION:=2.24.0
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/intel/libva-utils/tar.gz/$(PKG_VERSION)?
PKG_HASH:=bf959a1ced3cde8176a7ff50ad358ee98e93301ac068581a8b2617c5b83afcb3
PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=COPYING

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk

NATIVE_DEV_DEPENDS:=libva-dev libdrm-dev LIBVA_WAYLAND:libwayland-dev LIBVA_X11:libX11-dev
PKG_CONFIG_DEPENDS+=CONFIG_LIBVA_DRM CONFIG_LIBVA_WAYLAND CONFIG_LIBVA_X11

define Package/libva-utils
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=VA-API driver capability checker (vainfo)
  URL:=https://github.com/intel/libva-utils
  DEPENDS:=+libva +LIBVA_DRM:libdrm +LIBVA_WAYLAND:libwayland +LIBVA_X11:libX11
endef

MESON_ARGS += -Ddrm=$(if $(CONFIG_LIBVA_DRM),true,false) \
	-Dwayland=$(if $(CONFIG_LIBVA_WAYLAND),true,false) \
	-Dx11=$(if $(CONFIG_LIBVA_X11),true,false) -Dwin32=false -Dtests=false

define Build/Compile
	$(call Build/Compile/Meson,vainfo/vainfo)
endef

define Build/Install
endef

define Package/libva-utils/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/usr/share/licenses/libva-utils
	$(INSTALL_BIN) $(MESON_BUILD_DIR)/vainfo/vainfo $(1)/usr/bin/
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/COPYING $(1)/usr/share/licenses/libva-utils/
endef

$(eval $(call BuildPackage,libva-utils))
