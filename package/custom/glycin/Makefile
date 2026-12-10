include $(TOPDIR)/rules.mk

PKG_NAME:=glycin
PKG_VERSION:=2.2.6
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION)-vendor.tar.zst
PKG_SOURCE_PROTO:=cargo-vendor-archive
PKG_VENDOR_FILE:=glycin-2.2.6.tar.xz
PKG_VENDOR_URL:=https://download.gnome.org/sources/glycin/2.2/
PKG_VENDOR_HASH:=6a114aa1117ec2d7bd578c8cefd235d993304dedfd1a62575dc31be9a146b791
PKG_HASH:=c4efb0d6b73683abf3997a6dc6d5fe12638e6a3844a346e594cee2d8c9d5c9cd
PKG_LICENSE:=LGPL-2.1-or-later
NATIVE_DEV_DEPENDS:=librsvg-dev gtk4-dev libseccomp-dev fontconfig-dev
NATIVE_TOOL_DEPENDS:=glib2-utils libclang clang
GNOME_DEV_DEPENDS:=+gtk4-dev +fontconfig-dev +libseccomp-dev
GNOME_TITLE:=Sandboxed GNOME image decoders
GNOME_DEPENDS:=+librsvg +glib2-gir +gtk4 +libseccomp +fontconfig +bubblewrap +libstdcpp
GNOME_MESON_ARGS:=-Dglycin-loaders=true -Dloaders=glycin-image-rs,glycin-svg -Dlibglycin=true -Dlibglycin-gtk4=true -Dintrospection=true -Dvapi=false -Dtests=false -Dglycin-thumbnailer=true -Dlto=false

include $(INCLUDE_DIR)/gnome-package.mk
include $(INCLUDE_DIR)/gnome-rust.mk

$(eval $(call BuildPackage,$(PKG_NAME)))

$(eval $(call BuildPackage,$(PKG_NAME)-dev))
