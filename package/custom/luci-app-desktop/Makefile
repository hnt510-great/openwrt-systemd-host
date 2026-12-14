include $(TOPDIR)/rules.mk

PKG_VERSION:=1.0.0
PKG_RELEASE:=2
PKG_LICENSE:=GPL-2.0-only

# Keep translation upgrades tied to the app and above the old YY.day Git versions.
PKG_PO_VERSION:=2026.$(PKG_VERSION)-r$(PKG_RELEASE)

LUCI_TITLE:=LuCI control for the OpenWrt desktop session
LUCI_DEPENDS:=@OPENWRT_SYSTEMD +openwrt-desktop-base +luci-base +rpcd-mod-ucode +ucode-mod-fs +coreutils
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
