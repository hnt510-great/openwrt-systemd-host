include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kquickcharts
PKG_VERSION:=6.33.0
PKG_RELEASE:=2
PKG_SOURCE:=kquickcharts-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=159ffa25099f9bf45888e437ed48fc1a95cada9bb643bf49b78e224e24fc8f21
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KQuickCharts
KF6_DEPENDS:=+qt6base-gui +qt6quick +qt6quick-controls2

NATIVE_DEV_DEPENDS:=qt6quick-dev qt6shadertools-dev
NATIVE_TOOL_DEPENDS:=qt6shadertools-dev spirv-tools

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
