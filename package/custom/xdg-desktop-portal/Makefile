include $(TOPDIR)/rules.mk

PKG_NAME:=xdg-desktop-portal
PKG_VERSION:=1.22.2
PKG_RELEASE:=1
PKG_SOURCE:=xdg-desktop-portal-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://github.com/flatpak/xdg-desktop-portal/releases/download/$(PKG_VERSION)
PKG_HASH:=f2e13b816eccca84d3986fc4cd7fd64234fdd2a2d13b45f76e6ccde30a257473
PKG_LICENSE:=LGPL-2.1-or-later
PKG_LICENSE_FILES:=COPYING
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=glib2-dev gst1-plugins-base-dev json-glib-dev libdrm-dev \
	libfuse3-dev libgdk-pixbuf-dev libpipewire-dev systemd-dev
NATIVE_TOOL_DEPENDS:=glib2-utils bubblewrap

FLATPAK_INTERFACES_VERSION:=1.18.6
FLATPAK_INTERFACES_FILE:=flatpak-$(FLATPAK_INTERFACES_VERSION).tar.xz
FLATPAK_INTERFACES_HASH:=a822afacfc3a36196dbf7fa567f8d366114779564146903fceef0805b5147a14

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk

FLATPAK_INTERFACES_DIR:=$(PKG_BUILD_DIR)/flatpak-interfaces

define Download/flatpak-interfaces
  URL:=https://github.com/flatpak/flatpak/releases/download/$(FLATPAK_INTERFACES_VERSION)
  URL_FILE:=$(FLATPAK_INTERFACES_FILE)
  FILE:=$(FLATPAK_INTERFACES_FILE)
  HASH:=$(FLATPAK_INTERFACES_HASH)
endef

define Package/xdg-desktop-portal
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=xdg-desktop-portal for the native desktop
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC @OPENWRT_SYSTEMD +glib2 +json-glib +libfuse3 +fuse3-utils +libgdk-pixbuf +libgst1pbutils +libpipewire +libsystemd +bubblewrap
endef

MESON_ARGS += --prefix=/usr --libdir=lib --sysconfdir=/etc --localstatedir=/var \
	-Ddefault_library=shared --wrap-mode=nodownload -Dflatpak-interfaces=enabled \
	-Dflatpak-interfaces-dir=/work/src/flatpak-interfaces -Dgeoclue=disabled \
	-Dgudev=disabled -Dsystemd=enabled -Ddocumentation=disabled -Dtests=disabled \
	-Dinstalled-tests=false -Dman-pages=disabled -Dsystemd-user-unit-dir=/usr/lib/systemd/user

define Build/Prepare
	$(call Build/Prepare/Default)
	rm -rf $(FLATPAK_INTERFACES_DIR)
	mkdir -p $(FLATPAK_INTERFACES_DIR)
	$(HOST_TAR) -C $(FLATPAK_INTERFACES_DIR) --strip-components=2 -xJf $(DL_DIR)/$(FLATPAK_INTERFACES_FILE) \
		flatpak-$(FLATPAK_INTERFACES_VERSION)/data/org.freedesktop.portal.Flatpak.xml
endef

define Package/xdg-desktop-portal-dev/install
	$(INSTALL_DIR) $(1)/usr/share/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/share/pkgconfig/*.pc $(1)/usr/share/pkgconfig/
endef
define Package/xdg-desktop-portal/install
	$(INSTALL_DIR) $(1)/usr/libexec $(1)/usr/lib/systemd $(1)/usr/share
	$(CP) $(PKG_INSTALL_DIR)/usr/libexec/. $(1)/usr/libexec/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/systemd/user $(1)/usr/lib/systemd/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/dbus-1 $(1)/usr/share/
endef

$(eval $(call Download,flatpak-interfaces))
define Package/xdg-desktop-portal-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for xdg-desktop-portal
  DEPENDS:=+xdg-desktop-portal
endef

$(eval $(call BuildPackage,xdg-desktop-portal))
$(eval $(call BuildPackage,xdg-desktop-portal-dev))
