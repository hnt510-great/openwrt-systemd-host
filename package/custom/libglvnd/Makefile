include $(TOPDIR)/rules.mk

PKG_NAME:=libglvnd
PKG_VERSION:=1.7.0
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/NVIDIA/libglvnd/tar.gz/refs/tags/
PKG_SOURCE_URL_FILE:=v$(PKG_VERSION)
PKG_HASH:=073e7292788d4d3eeb45ea6c7bdcce9bfdb3b3eef8d7dbd47f2f30dce046ef98
PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=README.md
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk

NATIVE_DEV_DEPENDS:=LIBGLVND_X11:libX11-dev LIBGLVND_X11:libXext-dev LIBGLVND_X11:xorgproto
PKG_CONFIG_DEPENDS+=CONFIG_LIBGLVND_X11 CONFIG_LIBGLVND_GLX

MESON_ARGS += -Dx11=$(if $(CONFIG_LIBGLVND_X11),enabled,disabled) \
	-Dglx=$(if $(CONFIG_LIBGLVND_GLX),enabled,disabled) -Degl=true -Dhgl=false \
	-Dgles1=true -Dgles2=true

define Package/libglvnd
  SECTION:=libs
  CATEGORY:=Libraries
  SUBMENU:=Video
  TITLE:=Vendor-neutral EGL and OpenGL dispatch
  URL:=https://github.com/NVIDIA/libglvnd
  DEPENDS:=+LIBGLVND_X11:libX11 +LIBGLVND_X11:libXext
endef

define Package/libglvnd/config
config LIBGLVND_X11
	bool "GLVND X11 support"
	default y

config LIBGLVND_GLX
	bool "GLVND GLX dispatch"
	depends on LIBGLVND_X11
	default y
endef

define Package/libglvnd/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/lib*.so.* $(1)/usr/lib/
endef

$(eval $(call BuildPackage,libglvnd))

define Package/libglvnd-dev
  $(call Package/libglvnd)
  TITLE+= development files
  ABI_VERSION:=
  DEPENDS:=+libglvnd +LIBGLVND_GLX:libX11-dev
endef

define Package/libglvnd-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/lib*.so $(1)/usr/lib/
	$(INSTALL_DIR) $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/*.pc $(1)/usr/lib/pkgconfig/
endef

$(eval $(call BuildPackage,libglvnd-dev))
