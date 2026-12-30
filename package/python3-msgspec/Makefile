# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=python3-msgspec
PKG_VERSION:=0.20.0
PKG_RELEASE:=2

PYPI_NAME:=msgspec
PKG_HASH:=692349e588fde322875f8d3025ac01689fead5901e7fb18d6870a44519d62a29

PKG_LICENSE:=BSD-3-Clause
PKG_LICENSE_FILES:=LICENSE

NATIVE_TOOL_DEPENDS:=python3 python3-build python3-installer python3-setuptools python3-setuptools-scm
NATIVE_DEV_DEPENDS:=python3-dev

include $(TOPDIR)/feeds/packages/lang/python/pypi.mk
include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/feeds/packages/lang/python/python3-package.mk

define Package/python3-msgspec
  SECTION:=lang
  CATEGORY:=Languages
  SUBMENU:=Python
  TITLE:=Fast JSON/MessagePack library
  URL:=https://jcristharif.com/msgspec/
  DEPENDS:=+python3
endef

define Package/python3-msgspec/description
  msgspec is a fast serialization and validation library, with built-in
  support for JSON, MessagePack, YAML, and TOML.
endef

$(eval $(call Py3Package,python3-msgspec))
$(eval $(call BuildPackage,python3-msgspec))
