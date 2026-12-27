include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kirigami
PKG_VERSION:=6.33.0
PKG_RELEASE:=2
PKG_SOURCE:=kirigami-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=2c92fcac6ba5361257920aa85b1395dac34b89932fffa3e471a546968d432e01
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.0-or-later LGPL-2.1-or-later (LGPL-2.1-only OR LGPL-3.0-only OR LicenseRef-KDE-Accepted-LGPL)
PKG_LICENSE_FILES:=LICENSES/GPL-2.0-or-later.txt LICENSES/LGPL-2.0-or-later.txt \
	LICENSES/LGPL-2.1-or-later.txt LICENSES/LGPL-2.1-only.txt \
	LICENSES/LGPL-3.0-only.txt LICENSES/LicenseRef-KDE-Accepted-LGPL.txt

CMAKE_BINARY_SUBDIR:=build
KF6_TITLE:=Kirigami
KF6_DEPENDS:=+qt6base-dbus +qt6base-concurrent +qt6svg \
	+qt6quick-qml-mod-qtquick-controls
KF6_CMAKE_OPTIONS:=-DCMAKE_DISABLE_FIND_PACKAGE_OpenMP=ON

NATIVE_DEV_DEPENDS:=qt6quick-dev qt6shadertools-dev qt6svg-dev
NATIVE_TOOL_DEPENDS:=qt6shadertools-dev spirv-tools

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
