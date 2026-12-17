include $(TOPDIR)/rules.mk

PKG_NAME:=python-pyparsing
PKG_VERSION:=3.3.4
PKG_RELEASE:=1

PYPI_NAME:=pyparsing
PKG_HASH:=dc235457bb2f8ec8dd7c902195634c4287a65c7a8cd616570a530538299fc260
PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=LICENSE


include $(TOPDIR)/feeds/packages/lang/python/pypi.mk
NATIVE_TOOL_DEPENDS:=python3 python3-build python3-installer python3-flit-core

include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/feeds/packages/lang/python/python3-package.mk

define Package/python3-pyparsing
  SECTION:=lang
  CATEGORY:=Languages
  SUBMENU:=Python
  TITLE:=Python parsing library for build tools
  URL:=https://github.com/pyparsing/pyparsing

endef

Host/Compile=$(Py3Host/Compile/Bootstrap)

$(eval $(call Py3Package,python3-pyparsing))
$(eval $(call BuildPackage,python3-pyparsing))
