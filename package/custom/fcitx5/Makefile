include $(TOPDIR)/rules.mk

PKG_NAME:=fcitx5
PKG_VERSION:=5.1.25
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.zst
PKG_SOURCE_URL:=https://download.fcitx-im.org/fcitx5/fcitx5/
PKG_HASH:=4437c094a193130532771065af86045bd32264070c267f1d62db450a41dbc72f
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
NATIVE_DEV_DEPENDS:=extra-cmake-modules-dev nlohmannjson-dev libuv-dev dbus-dev util-linux-dev libexpat-dev libxkbcommon-dev xkeyboard-config-dev libwayland-dev wayland-protocols-dev libcairo-dev libpango-dev libgdk-pixbuf-dev glib2-dev zlib-dev
NATIVE_TOOL_DEPENDS:=iso-codes wayland-scanner gettext-tools
CMAKE_INSTALL:=1
include $(INCLUDE_DIR)/package.mk

include $(INCLUDE_DIR)/cmake.mk

define Package/fcitx5
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Fcitx5 Wayland input method framework
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +libstdcpp +libuv +libdbus +libuuid +libexpat +libxkbcommon +xkeyboard-config +iso-codes +libwayland +libcairo +libpango +libgdk-pixbuf +glib2 +zlib
endef

CMAKE_OPTIONS += -DCMAKE_INSTALL_LIBDIR=lib \
	-DENABLE_X11=OFF -DENABLE_WAYLAND=ON -DENABLE_TEST=OFF -DENABLE_TESTING_ADDONS=OFF \
	-DENABLE_ENCHANT=OFF -DENABLE_XDGAUTOSTART=OFF -DBUILD_SPELL_DICT=OFF \
	-DENABLE_RSVG=OFF -DUSE_SYSTEMD=OFF -DEVENT_LOOP_BACKEND=libuv \
	-DUSE_SYSTEM_PLASMA_WAYLAND_PROTOCOLS=OFF \
	-DISOCODES_ISO639_JSON=/usr/share/iso-codes/json/iso_639-3.json

define Package/fcitx5/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/usr/lib $(1)/usr/share $(1)/usr/share/applications
	$(CP) $(PKG_INSTALL_DIR)/usr/bin/* $(1)/usr/bin/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/*.so.* $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/fcitx5 $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/fcitx5 $(1)/usr/share/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/icons $(1)/usr/share/
	$(INSTALL_DATA) $(PKG_INSTALL_DIR)/usr/share/applications/org.fcitx.Fcitx5.desktop $(1)/usr/share/applications/
endef
$(eval $(call BuildPackage,fcitx5))


define Package/fcitx5-dev
  $(call Package/fcitx5)
  TITLE+= development files
  DEPENDS:=+fcitx5
endef

define Package/fcitx5-dev/install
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

$(eval $(call BuildPackage,fcitx5-dev))
