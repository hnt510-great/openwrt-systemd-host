include $(TOPDIR)/rules.mk

PKG_NAME:=libibus
PKG_VERSION:=1.5.35
PKG_RELEASE:=1
PKG_SOURCE:=ibus-1.5.35.tar.gz
PKG_SOURCE_URL:=https://github.com/ibus/ibus/releases/download/1.5.35/
PKG_HASH:=a4fe45deae5d751a3587a81deebe59e17962286f71af41675894fa2ab96f59f4
PKG_BUILD_DIR:=$(BUILD_DIR)/ibus-$(PKG_VERSION)
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=glib2-gir-dev dbus-dev libX11-dev
NATIVE_TOOL_DEPENDS:=python3 glib2-utils autoconf automake libtool gettext-tools iso-codes

include $(INCLUDE_DIR)/package.mk

define Package/libibus
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=IBus client API and GNOME introspection
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +glib2-gir +dbus +iso-codes +libX11
endef

NATIVE_CONFIGURE_ARGS += --disable-gtk2 --disable-gtk3 --disable-gtk4 --disable-ui --disable-appindicator \
	--disable-engine --disable-setup --disable-python-library --disable-python2 \
	--disable-xim --disable-wayland --disable-tests --disable-install-tests \
	--disable-emoji-dict --disable-unicode-dict --disable-dconf --disable-gtk-doc \
	--disable-systemd-services --disable-vala --disable-libnotify --enable-introspection
define Build/Prepare
	$(call Build/Prepare/Default)
	$(SED) 's/GTK_DOC_CHECK/IBUS_GTK_DOC_CHECK/g' \
		$(PKG_BUILD_DIR)/configure.ac $(PKG_BUILD_DIR)/m4/gtk-doc.m4
endef

define Build/Configure
	$(NATIVE_PKG_RUN) -- /usr/bin/autoreconf -fi
	$(call Build/Configure/Default)
endef

define Build/Compile
	$(call Build/Compile/Default,-C src)
endef

define Build/Install
	$(call Build/Install/Default,-C src install)
endef

define Package/libibus-dev
  $(call Package/libibus)
  TITLE+= development files
  DEPENDS:=+libibus +glib2-dev
endef

define Package/libibus-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig $(1)/usr/share/gir-1.0
	$(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so $(1)/usr/lib/
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/ibus-1.0.pc $(1)/usr/lib/pkgconfig/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/gir-1.0/*.gir $(1)/usr/share/gir-1.0/
endef

define Package/libibus/install
	$(INSTALL_DIR) $(1)/usr/lib/girepository-1.0
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libibus-1.0.so.* $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/girepository-1.0/*.typelib $(1)/usr/lib/girepository-1.0/
endef

$(eval $(call BuildPackage,libibus))
$(eval $(call BuildPackage,libibus-dev))
