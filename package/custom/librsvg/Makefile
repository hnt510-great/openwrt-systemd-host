include $(TOPDIR)/rules.mk

PKG_NAME:=librsvg
PKG_VERSION:=2.62.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION)-vendor.tar.zst
PKG_SOURCE_PROTO:=cargo-vendor-archive
PKG_VENDOR_FILE:=librsvg-2.62.4.tar.xz
PKG_VENDOR_URL:=https://download.gnome.org/sources/librsvg/2.62/
PKG_VENDOR_HASH:=c982b8157a054b803493bf994d31e50105eb948dd8da6b4ab9734e8d392712a3
PKG_HASH:=778fe51a47430772a45bc47ca4c4d6e5d41d250dac7270e085e4886b2c2c3fa6
PKG_LICENSE:=LGPL-2.1-or-later
NATIVE_DEV_DEPENDS:=libcairo-dev libpango-dev libxml2-dev libgdk-pixbuf-dev
NATIVE_TOOL_DEPENDS:=cargo-c glib2-utils
GNOME_DEV_DEPENDS:=+libcairo-dev +libgdk-pixbuf-dev +libpango-dev +libxml2-dev
GNOME_TITLE:=SVG image rendering library
GNOME_DEPENDS:=+glib2-gir +libcairo +libpango +libxml2 +libgdk-pixbuf +libstdcpp
GNOME_MESON_ARGS:=-Dintrospection=enabled -Dpixbuf=enabled -Dpixbuf-loader=enabled -Drsvg-convert=disabled -Ddocs=disabled -Dvala=disabled -Dtests=false -Davif=disabled

include $(INCLUDE_DIR)/gnome-package.mk
include $(INCLUDE_DIR)/gnome-rust.mk

MESON_ARGS += -Dtriplet=$(RUSTC_TARGET_ARCH)

$(eval $(call BuildPackage,$(PKG_NAME)))

$(eval $(call BuildPackage,$(PKG_NAME)-dev))
