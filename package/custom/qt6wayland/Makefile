include $(TOPDIR)/rules.mk

PKG_NAME:=qt6wayland
PKG_VERSION:=6.12.1
PKG_RELEASE:=1
PKG_SOURCE:=qtwayland-everywhere-src-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.qt.io/archive/qt/6.12/$(PKG_VERSION)/submodules/
PKG_BUILD_DIR:=$(BUILD_DIR)/qtwayland-everywhere-src-$(PKG_VERSION)
PKG_HASH:=226cafcfd3b8c009f178d157d0772f902f6ee693ee39d219aba50eef0473c143
PKG_LICENSE:=LGPL-3.0-only GPL-2.0-only GPL-3.0-only
PKG_LICENSE_FILES:= \
	LICENSES/LicenseRef-Qt-Commercial.txt \
	LICENSES/LGPL-3.0-only.txt \
	LICENSES/GPL-2.0-only.txt \
	LICENSES/GPL-3.0-only.txt
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
# Starting in Qt 6.11, qtbase builds libQt6WaylandClient, qtwaylandscanner
# and the core Wayland client QPA plugins (owned by qt6waylandclient /
# qt6waylandclient-dev in feeds/video/frameworks/qt6/qt6base). This recipe
# only packages optional extra client plugins from the qtwayland submodule.
NATIVE_DEV_DEPENDS:=qt6waylandclient-dev qt6svg-dev
NATIVE_TOOL_DEPENDS:=wayland-scanner

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk

CMAKE_OPTIONS += \
	-DQT_GENERATE_SBOM=OFF \
	-DFEATURE_wayland_client=ON \
	-DFEATURE_wayland_server=OFF \
	-DFEATURE_wayland_decoration_adwaita=ON \
	-DFEATURE_wayland_client_ivi_shell=ON \
	-DFEATURE_wayland_client_qt_shell=ON \
	-DCMAKE_DISABLE_FIND_PACKAGE_Qt6Quick=ON \
	-DCMAKE_DISABLE_FIND_PACKAGE_Qt6Quick3D=ON \
	-DCMAKE_DISABLE_FIND_PACKAGE_Qt6Test=ON

define Package/qt6wayland-extras
  SECTION:=video-frameworks
  CATEGORY:=Video
  SUBMENU:=Frameworks and Toolkits
  TITLE:=Qt6 Wayland extra client plugins (Adwaita/IVI/Qt-shell)
  URL:=https://www.qt.io
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +qt6waylandclient +qt6base-dbus +qt6svg +libstdcpp
endef

define Package/qt6wayland-extras/install
	$(INSTALL_DIR) $(1)/usr/lib/qt6/plugins
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/qt6/plugins/wayland-decoration-client \
		$(PKG_INSTALL_DIR)/usr/lib/qt6/plugins/wayland-shell-integration \
		$(1)/usr/lib/qt6/plugins/
endef

$(eval $(call BuildPackage,qt6wayland-extras))
