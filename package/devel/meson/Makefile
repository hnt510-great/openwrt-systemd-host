include $(TOPDIR)/rules.mk

PKG_NAME:=meson
PKG_VERSION:=1.11.2
PKG_RELEASE:=1

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://github.com/mesonbuild/meson/releases/download/$(PKG_VERSION)
PKG_HASH:=698feae069cef3ecd4d7aaf281d7df359bdfcf555a9a1564383d3b913fa8a736

PKG_MAINTAINER:=Andre Heider <a.heider@gmail.com>
PKG_LICENSE:=Apache-2.0
PKG_LICENSE_FILES:=COPYING

PKG_BUILD_DEPENDS:=python3 python-build python-installer python-setuptools python-wheel

include $(INCLUDE_DIR)/package.mk

define Package/meson
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=High productivity build system
  URL:=https://mesonbuild.com/
  DEPENDS:=+python3 +ninja
endef

define Package/meson/description
  Meson is an open source build system meant to be both extremely fast and
  user friendly.
endef

NATIVE_TOOL_DEPENDS:=python3 python3-build python3-installer python3-setuptools python3-wheel

define Build/Configure
endef

define Build/Compile
	$(NATIVE_PKG_RUN) -- /usr/bin/python3 -m build \
		--no-isolation \
		--outdir /work/src/openwrt-build \
		--wheel \
		/work/src
endef

define Build/Install
	$(NATIVE_PKG_RUN) --script ' \
		/usr/bin/python3 -m installer \
			--overwrite-existing \
			--destdir /work/destdir \
			--compile-bytecode 0 \
			--prefix /usr \
			/work/src/openwrt-build/meson-$(PKG_VERSION)-*.whl \
	'
endef

define Package/meson/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/usr/lib/python3.14/site-packages
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/meson $(1)/usr/bin/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/python3.14/site-packages/* $(1)/usr/lib/python3.14/site-packages/
endef

$(eval $(call BuildPackage,meson))
