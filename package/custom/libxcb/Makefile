include $(TOPDIR)/rules.mk

PKG_NAME:=libxcb
PKG_VERSION:=1.17.0
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://xcb.freedesktop.org/dist/
PKG_HASH:=599ebf9996710fea71622e6e184f3a8ad5b43d0e5fa8c4e407123c88a59a6d55

XORG_DEPENDS:=+libXau +libXdmcp

XORG_DEV_DEPENDS:=libXau-dev libXdmcp-dev xcb-proto

include ../xorg-client.mk

NATIVE_CONFIGURE_ARGS += --enable-xinput --enable-xkb --without-doxygen

$(call BuildPackageXorgClient)
