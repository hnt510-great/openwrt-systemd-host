include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kwindowsystem
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kwindowsystem-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=1ca3494a26ef7dd0a77e71739bd08393b526c750749373ef2bfaaea24e0a4946
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Window System
KF6_DEPENDS:=+qt6base-gui +qt6quick-qml +libX11 +libXfixes +libxcb +libxcb-keysyms \
	+libxcb-render-util +libxcb-wm +qt6waylandclient
# Both backends are built: native Wayland for desktop sessions and X11 for
# applications started through XWayland.
KF6_CMAKE_OPTIONS:=-DKWINDOWSYSTEM_QML=ON -DKWINDOWSYSTEM_WAYLAND=ON \
	-DKWINDOWSYSTEM_X11=ON

NATIVE_DEV_DEPENDS:=libX11-dev libXfixes-dev libwayland-dev libxcb-dev libxcb-keysyms-dev \
	libxcb-render-util-dev libxcb-wm-dev plasma-wayland-protocols-dev qt6quick-dev qt6waylandclient-dev \
	wayland-protocols-dev
NATIVE_TOOL_DEPENDS:=wayland-scanner

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
