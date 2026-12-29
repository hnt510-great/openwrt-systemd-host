include $(TOPDIR)/rules.mk

PKG_NAME:=fitblk
PKG_RELEASE:=2
PKG_LICENSE:=GPL-2.0-only
PKG_MAINTAINER:=Daniel Golle <daniel@makrotopia.org>

PKG_BUILD_DIR := $(BUILD_DIR)/$(PKG_NAME)

PKG_FLAGS:=nonshared

NATIVE_DEV_DEPENDS:=linux-uapi-headers
LINUX_TOOLS_NEED_HEADERS:=1
include $(TOPDIR)/package/devel/linux-tools.mk

include $(INCLUDE_DIR)/package.mk

define Package/fitblk
  HIDDEN:=1
  SECTION:=base
  CATEGORY:=Base system
  TITLE:=fitblk firmware release tool
  DEPENDS:=+fit-check-sign
endef

define Package/fitblk/description
Release uImage.FIT block devices using ioctl.
endef

define Build/Configure
	$(NATIVE_PKG_RUN) --script 'mkdir -p linux && cp $(LINUX_TOOLS_HEADERS)/include/uapi/linux/fitblk.h linux/'
endef

NATIVE_EXTRA_CFLAGS += -I. -Wall -Werror

define Package/fitblk/install
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/fitblk $(1)/usr/sbin/
	$(INSTALL_DIR) $(1)/lib/upgrade
	$(INSTALL_DATA) ./files/fit.sh $(1)/lib/upgrade
endef

$(eval $(call BuildPackage,fitblk))
