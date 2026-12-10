include $(TOPDIR)/rules.mk

PKG_NAME:=loupe
PKG_VERSION:=51.2
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION)-vendor.tar.zst
PKG_SOURCE_PROTO:=cargo-vendor-archive
PKG_VENDOR_FILE:=loupe-51.2.tar.xz
PKG_VENDOR_URL:=https://download.gnome.org/sources/loupe/51/
PKG_VENDOR_HASH:=64ae1f9b381227eada39cb659edf29656ff7e42348823391678fcc01cdac01b8
PKG_HASH:=826bbe30f802bd1e7ebfc5fd8f8f3bc1993e27ad539f7664d2812c1c55b181e8
PKG_LICENSE:=GPL-3.0-or-later
PKG_LICENSE_FILES:=COPYING.md
NATIVE_DEV_DEPENDS:=gtk4-dev libadwaita-dev libgweather-dev libseccomp-dev \
	liblcms2-dev glycin-dev
NATIVE_TOOL_DEPENDS:=desktop-file-utils glib2-utils gettext-tools
GNOME_TITLE:=GNOME Image Viewer
GNOME_DEPENDS:=+glib2 +gtk4 +libadwaita +libgweather +libseccomp +liblcms2 +glycin
GNOME_MESON_ARGS:=-Dprofile=release -Dx11=enabled

include $(INCLUDE_DIR)/gnome-package.mk
include $(INCLUDE_DIR)/gnome-rust.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
