include $(TOPDIR)/rules.mk

PKG_NAME:=libime
PKG_VERSION:=1.1.18
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION)_dict.tar.zst
PKG_SOURCE_URL:=https://download.fcitx-im.org/fcitx5/libime/
PKG_HASH:=fabe332908d7b0612cd3136dd50487c6ead36e0bd03c1dafb544e41312cbd0cb
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
NATIVE_DEV_DEPENDS:=extra-cmake-modules-dev fcitx5-dev boost-dev libzstd-dev zlib-dev
CMAKE_INSTALL:=1
include $(INCLUDE_DIR)/package.mk

include $(INCLUDE_DIR)/cmake.mk

define Package/libime
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=Chinese Pinyin engine and offline dictionaries
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +fcitx5 +boost-iostreams +libzstd +zlib +libstdcpp
endef

CMAKE_OPTIONS += -DENABLE_TEST=OFF -DENABLE_DATA=ON -DENABLE_TOOLS=ON \
	-DCMAKE_SKIP_RPATH=OFF -DCMAKE_BUILD_RPATH_USE_ORIGIN=ON \
	-DCMAKE_SKIP_INSTALL_RPATH=ON

define Package/libime-dev
  $(call Package/libime)
  TITLE+= development files
  DEPENDS:=+libime
endef

define Package/libime-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib/cmake
	$(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libIME*.so $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/cmake/. $(1)/usr/lib/cmake/
endef

define Package/libime-tools
  $(call Package/libime)
  TITLE+= dictionary tools
  DEPENDS:=+libime
endef

define Package/libime-tools/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/libime_pinyindict $(1)/usr/bin/
endef

define Package/libime/install
	$(INSTALL_DIR) $(1)/usr/lib $(1)/usr/share
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so.* $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libime $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/libime $(1)/usr/share/
endef
$(eval $(call BuildPackage,libime))
$(eval $(call BuildPackage,libime-dev))
$(eval $(call BuildPackage,libime-tools))
