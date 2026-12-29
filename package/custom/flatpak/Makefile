include $(TOPDIR)/rules.mk

PKG_NAME:=flatpak
PKG_VERSION:=1.18.6
PKG_RELEASE:=1
PKG_SOURCE:=flatpak-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://github.com/flatpak/flatpak/releases/download/$(PKG_VERSION)
PKG_HASH:=a822afacfc3a36196dbf7fa567f8d366114779564146903fceef0805b5147a14
PKG_LICENSE:=LGPL-2.1-or-later
PKG_LICENSE_FILES:=COPYING
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=glib2-dev libcap-dev libarchive-dev libcurl-dev libxml2-dev libzstd-dev dconf-dev systemd-dev libfuse3-dev libostree-dev json-glib-dev appstream-dev libgdk-pixbuf-dev libpng-dev libjpeg-turbo-dev libtiff-dev libseccomp-dev libgpgme-dev libwayland-dev wayland-protocols-dev libXau-dev polkit-dev
NATIVE_TOOL_DEPENDS:=glib2-utils wayland-scanner python3 python3-pyparsing bubblewrap xdg-dbus-proxy

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk

define Package/flatpak
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=flatpak for the native Flatpak desktop
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC @OPENWRT_SYSTEMD +glib2 +libcap +libarchive +libcurl +libxml2 +libzstd +dconf +libsystemd +libfuse3 +fuse3-utils +@FUSE3_UTILS_SETUID +libostree +json-glib +appstream +libgdk-pixbuf +libseccomp +libgpgme +gnupg2 +gnupg2-utils +bubblewrap +xdg-dbus-proxy +dbus +polkit +coreutils +libwayland +libXau
  USERID:=flatpak=195:flatpak=195
endef

MESON_ARGS += --prefix=/usr --libdir=lib --sysconfdir=/etc --localstatedir=/var \
	-Ddefault_library=shared --wrap-mode=nodownload -Dsystem_helper=enabled -Dseccomp=enabled \
	-Dsystemd=enabled -Ddconf=enabled -Dgir=disabled -Dgtkdoc=disabled -Dman=disabled \
	-Dprivileged_group=root \
	-Ddocbook_docs=disabled -Dtests=false -Dinstalled_tests=false -Dmalcontent=disabled \
	-Dselinux_module=disabled -Dxauth=enabled -Dsystem_bubblewrap=/usr/bin/bwrap \
	-Dsystem_dbus_proxy=/usr/bin/xdg-dbus-proxy -Dsystem_fusermount=/usr/bin/fusermount3 \
	-Dsystem_install_dir=/var/lib/flatpak -Dsystemduserunitdir=/usr/lib/systemd/user \
	-Dsystemduserenvgendir=/usr/lib/systemd/user-environment-generators \
	-Dsystemdsystemenvgendir=/usr/lib/systemd/system-environment-generators

define Package/flatpak-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=flatpak development files
  DEPENDS:=+flatpak +glib2-dev +libostree-dev +dconf-dev +libgpgme-dev +json-glib-dev +libarchive-dev +libcurl-dev +libseccomp-dev +systemd-dev +libxml2-dev +libzstd-dev +polkit-dev +libXau-dev +libwayland-dev
endef

define Package/flatpak-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig
	$(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/*.pc $(1)/usr/lib/pkgconfig/
endef
define Package/flatpak/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/usr/lib $(1)/usr/libexec $(1)/usr/share $(1)/etc/profile.d \
		$(1)/usr/lib/tmpfiles.d
	$(INSTALL_DATA) ./files/flatpak-system-repository.conf $(1)/usr/lib/tmpfiles.d/
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/flatpak $(1)/usr/bin/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so.* $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/libexec/. $(1)/usr/libexec/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/systemd $(PKG_INSTALL_DIR)/usr/lib/sysusers.d $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/dbus-1 $(PKG_INSTALL_DIR)/usr/share/flatpak \
		$(PKG_INSTALL_DIR)/usr/share/polkit-1 $(1)/usr/share/
	$(INSTALL_DATA) ./files/05-openwrt-flatpak-admin.rules $(1)/usr/share/polkit-1/rules.d/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/etc/profile.d/flatpak.sh $(1)/etc/profile.d/
endef

define Package/flatpak/postinst
#!/bin/sh
[ -z "$$IPKG_INSTROOT" ] || exit 0
[ -d /run/systemd/system ] || exit 0
systemd-tmpfiles --create /usr/lib/tmpfiles.d/flatpak-system-repository.conf
systemctl daemon-reload
systemctl reload polkit.service || true
# dbus.service has no ExecReload; SIGHUP reloads activation and policy files.
systemctl kill --kill-whom=main --signal=HUP dbus.service || true
exit 0
endef

$(eval $(call BuildPackage,flatpak))
$(eval $(call BuildPackage,flatpak-dev))
