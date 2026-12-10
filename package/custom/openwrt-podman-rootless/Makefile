include $(TOPDIR)/rules.mk

PKG_NAME:=openwrt-podman-rootless
PKG_RELEASE:=3
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/openwrt-podman-rootless
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=OpenWrt rootless Podman account setup
  DEPENDS:=+podman +shadow +fuse-overlayfs +fuse3-utils +@FUSE3_UTILS_SETUID \
	+OPENWRT_SYSTEMD:acl +OPENWRT_SYSTEMD:flock
endef

define Build/Compile
endef

define Package/openwrt-podman-rootless/install
	$(INSTALL_DIR) $(1)/usr/sbin $(1)/usr/libexec $(1)/etc/init.d
	$(INSTALL_DIR) $(1)/etc/uci-defaults $(1)/etc/modules-boot.d
	$(INSTALL_BIN) ./files/podman-rootless-setup $(1)/usr/sbin/
	$(INSTALL_BIN) ./files/podman-tun-permissions $(1)/usr/libexec/
	$(INSTALL_BIN) ./files/podman-native-storage $(1)/usr/libexec/
	$(INSTALL_BIN) ./files/podman-rootless.init $(1)/etc/init.d/podman-rootless
	$(INSTALL_BIN) ./files/podman-rootless.defaults $(1)/etc/uci-defaults/99-podman-rootless
	$(INSTALL_DATA) ./files/30-podman-tun $(1)/etc/modules-boot.d/
ifeq ($(CONFIG_OPENWRT_SYSTEMD),y)
	$(INSTALL_DIR) $(1)/usr/lib/systemd/system/user@.service.d
	$(INSTALL_DATA) ./files/podman-rootless-prepare.service $(1)/usr/lib/systemd/system/
	$(INSTALL_DATA) ./files/user-podman-prepare.conf $(1)/usr/lib/systemd/system/user@.service.d/20-podman-prepare.conf
	$(INSTALL_BIN) ./files/podman-rootless-stop $(1)/usr/libexec/
	$(INSTALL_DATA) ./files/user-podman-stop.conf $(1)/usr/lib/systemd/system/user@.service.d/30-podman-stop.conf
	$(INSTALL_DATA) ./files/podman-rootless-stop@.service ./files/podman-rootless-storage.target $(1)/usr/lib/systemd/system/
	$(INSTALL_DIR) $(1)/usr/lib/systemd/system/mnt-.mount.d
	$(INSTALL_DATA) ./files/podman-storage-order.conf $(1)/usr/lib/systemd/system/mnt-.mount.d/30-podman-storage.conf
	$(INSTALL_DIR) $(1)/usr/lib/systemd/user/gnome-session-restart-dbus.service.d
	$(INSTALL_DATA) ./files/gnome-session-restart-dbus.conf $(1)/usr/lib/systemd/user/gnome-session-restart-dbus.service.d/30-podman-shutdown.conf
	$(INSTALL_DIR) $(1)/usr/lib/systemd/user/podman-pause-.scope.d
	$(INSTALL_DATA) ./files/podman-pause.conf $(1)/usr/lib/systemd/user/podman-pause-.scope.d/20-dbus-order.conf
	$(INSTALL_DATA) ./files/podman-quadlets.target $(1)/usr/lib/systemd/user/
	for unit in podman.service podman-restart.service podman-kube@.service; do \
		$(INSTALL_DIR) $(1)/usr/lib/systemd/user/$$$$unit.d; \
		$(INSTALL_DATA) ./files/podman-user-dbus.conf $(1)/usr/lib/systemd/user/$$$$unit.d/20-dbus-order.conf; \
	done
	for type in container pod kube; do \
		$(INSTALL_DIR) $(1)/usr/share/containers/systemd/users/$$$$type.d; \
		$(INSTALL_DATA) ./files/podman-quadlet.conf $(1)/usr/share/containers/systemd/users/$$$$type.d/20-openwrt-shutdown.conf; \
	done
	$(INSTALL_DIR) $(1)/usr/share/containers/systemd/users/network.d
	$(INSTALL_DATA) ./files/podman-user-dbus.conf $(1)/usr/share/containers/systemd/users/network.d/20-dbus-order.conf
endif
endef

define Package/openwrt-podman-rootless/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
[ -d /run/systemd/system ] || exit 0
systemctl daemon-reload || :
loginctl list-users --no-legend --no-pager 2>/dev/null | while read -r uid user rest; do
	[ "$$uid" -ge 1000 ] 2>/dev/null || continue
	[ -S "/run/user/$$uid/bus" ] || continue
	systemctl start "podman-rootless-stop@$$uid.service" || exit 1
	if systemctl --user --machine="$$user@.host" daemon-reload; then
		systemctl --user --machine="$$user@.host" start podman-quadlets.target || :
	fi
done || exit 1
exit 0
endef

$(eval $(call BuildPackage,openwrt-podman-rootless))
