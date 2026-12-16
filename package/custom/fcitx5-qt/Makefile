include $(TOPDIR)/rules.mk

PKG_NAME:=fcitx5-qt
PKG_VERSION:=5.1.17
PKG_RELEASE:=2
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.zst
PKG_SOURCE_URL:=https://download.fcitx-im.org/fcitx5/fcitx5-qt/
PKG_HASH:=47e5ca4b93489b60e3f51c464b06c15bc9c2447d83a224c6709e5333f7a1df8a
PKG_LICENSE:=LGPL-2.1-or-later
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=extra-cmake-modules-dev fcitx5-dev qt6waylandclient-dev libwayland-dev wayland-protocols-dev libX11-dev libxcb-dev libxkbcommon-dev
NATIVE_TOOL_DEPENDS:=gettext-tools wayland-scanner

# The input context uses QPA and private Qt Wayland window layouts.
PKG_PREPARE_CONTENT_HASH:=1
PKG_FILE_DEPENDS+=$(PKG_INFO_DIR)/qt6base-dev.dev-hash $(PKG_INFO_DIR)/qt6waylandclient-dev.dev-hash

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk
include $(INCLUDE_DIR)/nls.mk

CMAKE_OPTIONS += \
	-DENABLE_QT4=OFF -DENABLE_QT5=OFF -DENABLE_QT6=ON \
	-DENABLE_X11=ON -DENABLE_QT6_WAYLAND_WORKAROUND=ON \
	-DBUILD_ONLY_PLUGIN=OFF -DBUILD_STATIC_PLUGIN=OFF \
	-DCMAKE_INSTALL_LIBDIR=lib \
	-DCMAKE_INSTALL_QT6PLUGINDIR=/usr/lib/qt6/plugins

define Package/fcitx5-qt
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Fcitx5 Qt6 input method module
  URL:=https://github.com/fcitx/fcitx5-qt
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +fcitx5 +qt6base-core +qt6base-gui \
	+qt6base-widgets +qt6base-dbus +qt6waylandclient +libxkbcommon \
	+libX11 +libxcb +libstdcpp
endef

define Package/fcitx5-qt/install
	$(INSTALL_DIR) $(1)/usr/lib $(1)/usr/lib/qt6/plugins $(1)/usr/share
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libFcitx5Qt6*.so.* $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/qt6/plugins/. $(1)/usr/lib/qt6/plugins/
	[ ! -d $(PKG_INSTALL_DIR)/usr/share/fcitx5 ] || \
		$(CP) $(PKG_INSTALL_DIR)/usr/share/fcitx5 $(1)/usr/share/
endef

$(eval $(call BuildPackage,fcitx5-qt))
