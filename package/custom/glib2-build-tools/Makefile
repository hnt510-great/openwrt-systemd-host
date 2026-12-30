# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=glib2-build-tools
PKG_VERSION:=1
PKG_RELEASE:=4
PKG_LICENSE:=LGPL-2.1-or-later

include $(INCLUDE_DIR)/package.mk

define Package/glib2-build-tools
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=GLib native code generation tools
  DEPENDS:=+glib2-dev +glib2-utils +gio +gdbus +python3 +coreutils
endef

define Build/Compile
endef

# The generators and codegen modules are owned by glib2-dev.
define Package/glib2-build-tools/install
	:
endef

$(eval $(call BuildPackage,glib2-build-tools))
