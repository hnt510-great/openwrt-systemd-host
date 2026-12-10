# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=openwrt-build-deps
PKG_VERSION:=1
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/openwrt-build-deps
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Build OpenWrt on OpenWrt
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +native-build-deps \
	+git-http +ca-bundle +curl +wget-ssl +rsync +unzip \
	+bubblewrap +cpio +gnu-time +pahole +swig +xorriso
endef

define Package/openwrt-build-deps/description
  Selects the native toolchain and the source, sandbox, kernel and image
  utilities needed to use x86-64 OpenWrt as an OpenWrt build host.
endef

define Build/Compile
endef

define Package/openwrt-build-deps/install
	:
endef

$(eval $(call BuildPackage,openwrt-build-deps))
