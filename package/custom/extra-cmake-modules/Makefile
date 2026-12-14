include $(TOPDIR)/rules.mk

PKG_NAME:=extra-cmake-modules
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=fac715dbed88a9faa8ca0c43d7c2fc83d748707a5038178c472ed469cef6fd12
PKG_LICENSE:=BSD-3-Clause
PKG_INSTALL:=1

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk
CMAKE_OPTIONS += -DBUILD_TESTING=OFF -DBUILD_HTML_DOCS=OFF -DBUILD_MAN_DOCS=OFF -DBUILD_QTHELP_DOCS=OFF

define Package/extra-cmake-modules-dev
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=KDE extra CMake modules (build files)
endef

define Package/extra-cmake-modules-dev/install
	$(INSTALL_DIR) $(1)/usr/share
	$(CP) $(PKG_INSTALL_DIR)/usr/share/ECM $(1)/usr/share/
endef

$(eval $(call BuildPackage,extra-cmake-modules-dev))
