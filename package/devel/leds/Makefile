include $(TOPDIR)/rules.mk

PKG_NAME:=leds
PKG_RELEASE:=1

PKG_BUILD_PARALLEL:=1
PKG_MAINTAINER:=Florian Eckert <fe@dev.tdt.de>
PKG_LICENSE:=GPL-2.0-only

NATIVE_DEV_DEPENDS:=linux-uapi-headers libc-static
LINUX_TOOLS_FILES:=tools/leds
include $(TOPDIR)/package/devel/linux-tools.mk

include $(INCLUDE_DIR)/package.mk

define Package/leds/default
  SECTION:=devel
  CATEGORY:=Development
  URL:=https://www.kernel.org
endef

define Package/ledumon
  $(Package/leds/default)
  TITLE:=Monitoring userspace LEDs
  DEPENDS:=+kmod-leds-uleds
endef

define Package/ledumon/description
  This program creates a new userspace LED class device and monitors it.
  A timestamp and brightness value is printed each time the brightness
  changes.
endef

define Package/ledhwbmon
  $(Package/leds/default)
  TITLE:=Monitoring hardware controlled LED brightness
endef

define Package/ledhwbmon/description
  This program monitors LED brightness level changes having its origin
  in hardware/firmware, i.e. outside of kernel control. A timestamp and
  brightness value is printed each time the brightness changes.
endef

NATIVE_EXTRA_LDFLAGS += -static

define Build/Compile
	$(NATIVE_PKG_RUN) --script 'make -C tools/leds CFLAGS="$$$${CPPFLAGS-} $$$${CFLAGS-} $$$${LDFLAGS-} -Wall -Wextra"'
endef

define Package/ledumon/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/tools/leds/uledmon \
		$(1)/usr/bin/ledumon
endef

define Package/ledhwbmon/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/tools/leds/led_hw_brightness_mon \
		$(1)/usr/bin/ledhwbmon
endef

$(eval $(call BuildPackage,ledumon))
$(eval $(call BuildPackage,ledhwbmon))
