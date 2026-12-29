include $(TOPDIR)/rules.mk

PKG_NAME:=tmon
PKG_RELEASE:=1

PKG_MAINTAINER:=Florian Eckert <fe@dev.tdt.de>
PKG_LICENSE:=GPL-2.0-only

NATIVE_DEV_DEPENDS:=libncurses-dev
LINUX_TOOLS_FILES:=tools/thermal/tmon tools/build/Build.include
include $(TOPDIR)/package/devel/linux-tools.mk

include $(INCLUDE_DIR)/package.mk

define Package/tmon
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Thermal monitoring and testing tool
  URL:=https://www.kernel.org
  DEPENDS:=+libncursesw
endef

define Package/tmon/description
  As hardware vendors cope with the thermal constraints on their products,
  more and more sensors are added, new cooling capabilities are introduced.
  To expose such relationship to the userspace, Linux generic thermal layer
  introduced sysfs entry at /sys/class/thermal with a matrix of symbolic
  links, trip point bindings, and device instances. To traverse such
  matrix by hand is not a trivial task.
  'TMON' is conceived as a tool to help visualize, tune, and test the
  complex thermal subsystem.
endef

NATIVE_MAKE_FLAGS += -C tools/thermal/tmon

define Package/tmon/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/tools/thermal/tmon/tmon \
		$(1)/usr/bin/
endef

$(eval $(call BuildPackage,tmon))
