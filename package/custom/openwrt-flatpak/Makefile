include $(TOPDIR)/rules.mk

PKG_NAME:=openwrt-flatpak
PKG_VERSION:=1
PKG_RELEASE:=1
PKG_LICENSE:=MIT

include $(INCLUDE_DIR)/package.mk

define Package/openwrt-flatpak-base
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Ordinary-user Flatpak runtime and desktop base
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC @OPENWRT_SYSTEMD +flatpak +openwrt-desktop-base
endef

define Package/openwrt-flatpak
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Ordinary-user Flatpak integration for GNOME
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC @OPENWRT_SYSTEMD +openwrt-flatpak-base +openwrt-desktop-core +xdg-desktop-portal-gtk +xdg-desktop-portal-gnome
endef

define Build/Compile
	$(NATIVE_PKG_RUN) --script 'exec gcc $$$$CFLAGS $$$${CPPFLAGS:-} -Wall -Wextra \
		-o /work/src/desktop-no-caps /work/src/desktop-no-caps.c $$$$LDFLAGS'
endef

define Package/openwrt-flatpak-base/install
	$(INSTALL_DIR) $(1)/usr/sbin $(1)/usr/libexec $(1)/usr/share/xdg-desktop-portal
	$(INSTALL_BIN) ./files/flatpak-user-setup $(1)/usr/sbin/
	$(INSTALL_BIN) ./files/flatpak-user-link $(1)/usr/libexec/
	$(INSTALL_BIN) ./files/desktop-flatpak-session $(1)/usr/libexec/
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/desktop-no-caps $(1)/usr/libexec/
	$(INSTALL_DIR) $(1)/etc/udev/rules.d
	$(INSTALL_DATA) ./files/99-flatpak-fuse.rules $(1)/etc/udev/rules.d/
	$(INSTALL_DIR) $(1)/etc/hotplug.json.d $(1)/usr/lib/systemd/user
	$(INSTALL_DATA) ./files/flatpak-fuse.json $(1)/etc/hotplug.json.d/
	$(INSTALL_DATA) ./files/openwrt-flatpak-session.target $(1)/usr/lib/systemd/user/
endef

define Package/openwrt-flatpak/install
	:
endef

$(eval $(call BuildPackage,openwrt-flatpak-base))
$(eval $(call BuildPackage,openwrt-flatpak))
