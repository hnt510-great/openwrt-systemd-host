include $(TOPDIR)/rules.mk

PKG_NAME:=libvirt
PKG_VERSION:=12.10.0
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.libvirt.org/
PKG_HASH:=1971a88810afa93f9b82699e6c4a948664edef5aa91b19f1ffacb98b7093c588
PKG_LICENSE:=LGPL-2.1-or-later
PKG_LICENSE_FILES:=COPYING.LESSER
PKG_CPE_ID:=cpe:/a:libvirt:libvirt
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_TOOL_DEPENDS:=python3 xsltproc libxml2-utils
NATIVE_DEV_DEPENDS:=glib2-dev libgnutls-dev libxml2-dev libtirpc-dev libjson-c-dev \
	libnl-dev libcap-ng-dev libacl-dev libbsd-dev systemd-dev libpciaccess-dev \
	libpcap-dev libreadline-dev
PKG_CONFIG_DEPENDS:=CONFIG_TARGET_ROOTFS_PERSIST_VAR

# systemd identifies mounts by their canonical path, whereas /var usually
# aliases /tmp on OpenWrt. Keep both filesystem configurations usable.
LIBVIRT_STATE_PATH:=$(if $(CONFIG_TARGET_ROOTFS_PERSIST_VAR),/var,/tmp)/lib/libvirt
LIBVIRT_STATE_UNIT:=$(if $(CONFIG_TARGET_ROOTFS_PERSIST_VAR),var,tmp)-lib-libvirt.mount

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk

define Package/libvirt/Default
  SECTION:=utils
  CATEGORY:=Utilities
  SUBMENU:=Virtualization
  URL:=https://libvirt.org/
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC @OPENWRT_SYSTEMD
endef

define Package/libvirt
  $(call Package/libvirt/Default)
  SECTION:=libs
  CATEGORY:=Libraries
  SUBMENU:=
  TITLE:=Libvirt client and common libraries
  DEPENDS+=+glib2 +libgnutls +libxml2 +libtirpc +libjson-c +libnl-core +libnl-route +libcap-ng +libacl +libbsd
  DEPENDS+=+libudev-systemd +libpciaccess +libpcap
endef

define Package/virsh
  $(call Package/libvirt/Default)
  TITLE:=Libvirt virtual machine command line client
  DEPENDS+=+libvirt +libreadline
endef

define Package/libvirt-daemon
  $(call Package/libvirt/Default)
  TITLE:=Native systemd QEMU, storage, host device and network filter management
  DEPENDS+=+libvirt +virsh +qemu-x86_64-softmmu +qemu-img +kmod-tun +kvm-support +accel-support
  DEPENDS+=+coreutils +acl +shadow
  DEPENDS+=+swtpm +ovmf-bin +@QEMU_TPM +kmod-vfio-pci +nftables +kmod-nft-bridge
  DEPENDS+=+virtiofsd
  USERID:=libvirt-qemu=191:libvirt-qemu=191:kvm=34,render=43
endef

define Package/libvirt-daemon/conffiles
/etc/libvirt/
/etc/libvirt/libvirt.conf
/etc/libvirt/qemu.conf
/etc/libvirt/qemu-lockd.conf
/etc/libvirt/virtqemud.conf
/etc/libvirt/virtstoraged.conf
/etc/libvirt/virtsecretd.conf
/etc/libvirt/virtnodedevd.conf
/etc/libvirt/virtnwfilterd.conf
/etc/libvirt/nwfilter.conf
/etc/libvirt/virtlogd.conf
/etc/libvirt/virtlockd.conf
endef

MESON_ARGS += \
	--prefix=/usr --libdir=lib --libexecdir=libexec \
	--sysconfdir=/etc --localstatedir=/var \
	-Dsystem=false -Drunstatedir=/run -Dinitconfdir=/etc/default \
	-Dunitdir=/usr/lib/systemd/system -Dinit_script=systemd \
	-Dauto_features=disabled -Ddefault_library=shared \
	-Ddriver_libvirtd=enabled -Dlibvirtd=disabled \
	-Ddriver_remote=enabled -Dremote_default_mode=direct \
	-Ddriver_qemu=enabled -Ddriver_secret=enabled -Ddriver_storage=enabled -Dstorage_dir=enabled \
	-Ddriver_network=disabled -Ddriver_interface=disabled \
	-Ddriver_nodedev=enabled -Dudev=enabled -Dpciaccess=enabled \
	-Ddriver_nwfilter=enabled -Dfirewall_backend_priority=nftables -Dlibpcap=enabled \
	-Dhost_validate=enabled \
	-Djson_c=enabled -Dlibnl=enabled -Dcapng=enabled -Dreadline=enabled \
	-Dqemu_user=libvirt-qemu -Dqemu_group=libvirt-qemu \
	-Dqemu_datadir=/usr/share/qemu -Dqemu_moddir=/usr/lib/qemu \
	-Ddocs=disabled -Dtests=disabled -Dnls=disabled \
	-Dgit_werror=disabled -Dwerror=false

define Build/Compile
	$(call Build/Compile/Meson)
	$(INSTALL_DIR) $(MESON_BUILD_DIR)/docs
	$(NATIVE_PKG_RUN) -- /usr/bin/python3 /work/src/scripts/apibuild.py \
		/work/src/docs /work/src/$(MESON_BUILD_SUBDIR)/docs
endef

define Package/libvirt/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libvirt*.so.* $(1)/usr/lib/
endef

define Package/virsh/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/virsh $(1)/usr/bin/
endef

define Package/libvirt-daemon/install
	$(INSTALL_DIR) $(1)/usr/sbin $(1)/usr/lib $(1)/usr/share
	$(INSTALL_DIR) $(1)/etc/libvirt $(1)/usr/libexec
	$(INSTALL_DIR) $(1)/usr/lib/systemd/system $(1)/etc/systemd/system/multi-user.target.wants
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libvirt $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/libvirt $(1)/usr/share/
	$(CP) $(PKG_INSTALL_DIR)/etc/libvirt/. $(1)/etc/libvirt/
	for daemon in virtqemud virtstoraged virtsecretd virtnodedevd virtnwfilterd virtlogd virtlockd; do \
		$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/sbin/$$$$daemon $(1)/usr/sbin/; \
		$(CP) $(PKG_INSTALL_DIR)/usr/lib/systemd/system/$$$$daemon*.service \
			$(PKG_INSTALL_DIR)/usr/lib/systemd/system/$$$$daemon*.socket $(1)/usr/lib/systemd/system/; \
		$(INSTALL_DIR) $(1)/usr/lib/systemd/system/$$$$daemon.service.d; \
		$(INSTALL_DATA) ./files/daemon.conf $(1)/usr/lib/systemd/system/$$$$daemon.service.d/openwrt.conf; \
		for socket in $(PKG_INSTALL_DIR)/usr/lib/systemd/system/$$$$daemon*.socket; do \
			unit=$$$${socket##*/}; \
			$(INSTALL_DIR) $(1)/usr/lib/systemd/system/$$$$unit.d; \
			$(INSTALL_DATA) ./files/socket.conf $(1)/usr/lib/systemd/system/$$$$unit.d/openwrt.conf; \
		done; \
		$(LN) /usr/lib/systemd/system/$$$$daemon.socket $(1)/etc/systemd/system/multi-user.target.wants/; \
	done
	$(INSTALL_DATA) ./files/*.service $(1)/usr/lib/systemd/system/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/lib/systemd/system/virt-guest-shutdown.target $(1)/usr/lib/systemd/system/
	$(INSTALL_DATA) ./files/var-lib-libvirt.mount $(1)/usr/lib/systemd/system/$(LIBVIRT_STATE_UNIT)
	$(SED) 's,^Where=.*,Where=$(LIBVIRT_STATE_PATH),' $(1)/usr/lib/systemd/system/$(LIBVIRT_STATE_UNIT)
	$(INSTALL_DIR) $(1)/usr/lib/systemd/system/virtqemud.service.d
	$(INSTALL_DATA) ./files/qemu-service.conf $(1)/usr/lib/systemd/system/virtqemud.service.d/qemu.conf
	$(INSTALL_DATA) ./files/secret-service.conf $(1)/usr/lib/systemd/system/virtsecretd.service.d/secret.conf
	$(SED) 's,var-lib-libvirt.mount,$(LIBVIRT_STATE_UNIT),g' \
		$(1)/usr/lib/systemd/system/*.service \
		$(1)/usr/lib/systemd/system/virt*.d/*.conf
	$(INSTALL_DATA) ./files/qemu.conf $(1)/etc/libvirt/qemu.conf
	$(INSTALL_DATA) ./files/libvirt.conf $(1)/etc/libvirt/libvirt.conf
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/libexec/libvirt_iohelper $(1)/usr/libexec/
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/virt-host-validate $(1)/usr/bin/
	$(INSTALL_BIN) ./files/libvirt-openwrt-prepare ./files/libvirt-openwrt-guests ./files/libvirt-pipewire-access $(1)/usr/libexec/
	$(INSTALL_DATA) ./files/libvirt-pipewire-access@.path $(1)/usr/lib/systemd/system/
	$(INSTALL_DIR) $(1)/usr/lib/udev/rules.d
	$(INSTALL_DATA) ./files/65-libvirt-devices.rules $(1)/usr/lib/udev/rules.d/
	$(LN) /usr/lib/systemd/system/virtqemud.service $(1)/etc/systemd/system/multi-user.target.wants/
	$(LN) /usr/lib/systemd/system/libvirt-openwrt-guests.service $(1)/etc/systemd/system/multi-user.target.wants/
	$(INSTALL_DIR) $(1)/usr/share/libvirt/examples
	$(INSTALL_DATA) ./files/openwrt*.xml $(1)/usr/share/libvirt/examples/
	$(INSTALL_DIR) $(1)/usr/lib/upgrade/keep.d
	$(INSTALL_DATA) ./files/libvirt.keep $(1)/usr/lib/upgrade/keep.d/libvirt
endef

define Package/libvirt-daemon/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
if [ -d /run/systemd/system ]; then
	systemctl daemon-reload || exit 1
	if systemctl is-active --quiet libvirt-openwrt-guests.service; then
		systemctl start virt-guest-shutdown.target || exit 1
	fi
fi
if [ -e /etc/hotplug.d/drm/zz-libvirt-render ]; then
	logger -t libvirt-daemon "Notice: locally modified /etc/hotplug.d/drm/zz-libvirt-render retained; DRM render permissions are now managed by /usr/lib/udev/rules.d/65-libvirt-devices.rules"
fi
if [ -d /run/systemd/system ] && [ -x /usr/bin/udevadm ]; then
	/usr/bin/udevadm control --reload-rules 2>/dev/null || :
	/usr/bin/udevadm trigger --action=add --subsystem-match=misc --sysname-match=kvm 2>/dev/null || :
	/usr/bin/udevadm trigger --action=add --subsystem-match=drm --sysname-match='renderD*' 2>/dev/null || :
	/usr/bin/udevadm settle --timeout=10 2>/dev/null || :
fi
exit 0
endef

define Package/libvirt-daemon/postrm
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
if [ -d /run/systemd/system ] && [ -x /usr/bin/udevadm ]; then
	/usr/bin/udevadm control --reload-rules 2>/dev/null || :
	/usr/bin/udevadm trigger --action=add --subsystem-match=misc --sysname-match=kvm 2>/dev/null || :
	/usr/bin/udevadm trigger --action=add --subsystem-match=drm --sysname-match='renderD*' 2>/dev/null || :
	/usr/bin/udevadm settle --timeout=10 2>/dev/null || :
fi
exit 0
endef

define Package/libvirt-dev
  SECTION:=devel
  CATEGORY:=Development
  SUBMENU:=Libraries
  TITLE:=Development files for libvirt
  DEPENDS:=+libvirt
endef

define Package/libvirt-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/pkgconfig $(1)/usr/share/libvirt/api
	$(CP) $(PKG_INSTALL_DIR)/usr/include/libvirt $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libvirt*.so $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/pkgconfig/libvirt*.pc $(1)/usr/lib/pkgconfig/
	$(CP) $(MESON_BUILD_DIR)/docs/*api.xml $(1)/usr/share/libvirt/api/
	$(SED) 's|^libvirt_api=.*|libvirt_api=/usr/share/libvirt/api/libvirt-api.xml|;s|^libvirt_qemu_api=.*|libvirt_qemu_api=/usr/share/libvirt/api/libvirt-qemu-api.xml|;s|^libvirt_lxc_api=.*|libvirt_lxc_api=/usr/share/libvirt/api/libvirt-lxc-api.xml|' $(1)/usr/lib/pkgconfig/libvirt.pc
endef

$(eval $(call BuildPackage,libvirt))
$(eval $(call BuildPackage,libvirt-dev))
$(eval $(call BuildPackage,virsh))
$(eval $(call BuildPackage,libvirt-daemon))
