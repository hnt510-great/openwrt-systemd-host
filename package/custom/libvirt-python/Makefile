include $(TOPDIR)/rules.mk
PKG_NAME:=libvirt-python
PKG_VERSION:=12.10.0
PKG_RELEASE:=1
PKG_SOURCE:=libvirt-python-12.10.0.tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/libvirt/libvirt-python/tar.gz/refs/tags/
PKG_SOURCE_URL_FILE:=v$(PKG_VERSION)
PKG_HASH:=0369fe457af15853324cf46053481355bac49183ad76c4c050798e0dc6f01a06
PKG_LICENSE:=LGPL-2.1-or-later
NATIVE_DEV_DEPENDS:=python3-dev libvirt-dev
NATIVE_TOOL_DEPENDS:=python3 python3-build python3-installer python3-setuptools
include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/feeds/packages/lang/python/python3-package.mk

define Package/python3-libvirt
  SECTION:=lang
  CATEGORY:=Languages
  SUBMENU:=Python
  TITLE:=Libvirt Python bindings
  DEPENDS:=+python3 +libvirt
endef
$(eval $(call Py3Package,python3-libvirt))
$(eval $(call BuildPackage,python3-libvirt))
