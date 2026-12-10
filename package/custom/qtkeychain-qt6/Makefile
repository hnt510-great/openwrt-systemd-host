include $(TOPDIR)/rules.mk

PKG_NAME:=qtkeychain-qt6
PKG_VERSION:=0.18.0
PKG_RELEASE:=1
PKG_SOURCE:=qtkeychain-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://github.com/frankosterfeld/qtkeychain/archive/refs/tags/$(PKG_VERSION)/
PKG_BUILD_DIR:=$(BUILD_DIR)/qtkeychain-$(PKG_VERSION)
PKG_HASH:=837af59f2b950760a73eff81ccae817f7d3051183b447438dc610bb984a41691
PKG_LICENSE:=BSD-3-Clause
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
CMAKE_INSTALL:=1
NATIVE_DEV_DEPENDS:=qt6base-dev glib2-dev libgcrypt-dev libsecret-dev
NATIVE_TOOL_DEPENDS:=qt6tools-dev

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk

CMAKE_OPTIONS += \
	-DBUILD_WITH_QT6=ON \
	-DLIBSECRET_SUPPORT=ON \
	-DBUILD_TRANSLATIONS=OFF \
	-DBUILD_TEST_APPLICATION=OFF

define Package/qtkeychain-qt6
  SECTION:=libs
  CATEGORY:=Libraries
  SUBMENU:=KDE Frameworks 6
  TITLE:=Qt6 API for storing passwords securely (Secret Service)
  URL:=https://github.com/frankosterfeld/qtkeychain
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +qt6base-core +qt6base-dbus +libsecret +glib2 +libstdcpp
endef

define Package/qtkeychain-qt6/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libqt6keychain.so.* $(1)/usr/lib/
endef

$(eval $(call BuildPackage,qtkeychain-qt6))


define Package/qtkeychain-qt6-dev
  $(call Package/qtkeychain-qt6)
  TITLE+= development files
  DEPENDS:=+qtkeychain-qt6
endef

define Package/qtkeychain-qt6-dev/install
	$(INSTALL_DIR) $(1)/usr/lib
	for dir in include lib/cmake lib/pkgconfig share/pkgconfig share/gir-1.0; do \
		[ ! -d $(PKG_INSTALL_DIR)/usr/$$$$dir ] || { \
			$(INSTALL_DIR) $(1)/usr/$$$$dir && \
			$(CP) $(PKG_INSTALL_DIR)/usr/$$$$dir/. $(1)/usr/$$$$dir/; \
		}; \
	done
	for lib in $(PKG_INSTALL_DIR)/usr/lib/*.so; do \
		[ ! -L "$$$$lib" ] || $(CP) "$$$$lib" $(1)/usr/lib/; \
	done
endef

$(eval $(call BuildPackage,qtkeychain-qt6-dev))
