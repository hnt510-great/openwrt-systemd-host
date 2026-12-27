include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-ktexteditor
PKG_VERSION:=6.33.0
PKG_RELEASE:=2
PKG_SOURCE:=ktexteditor-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=9614ac436394e15703ca84278a062a74d4e167b7c9b044fe592ebc986c1dcba7
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KTextEditor
KF6_DEPENDS:=+qt6base-core +qt6base-gui +qt6base-widgets +qt6base-printsupport +qt6base-xml +qt6quick-qml +qt6speech +kf6-karchive +kf6-kauth +kf6-kcodecs +kf6-kcolorscheme +kf6-kcompletion +kf6-kconfig +kf6-kconfigwidgets +kf6-kcoreaddons +kf6-kguiaddons +kf6-ki18n +kf6-kiconthemes +kf6-kio +kf6-kparts +kf6-ktextwidgets +kf6-kwidgetsaddons +kf6-kxmlgui +kf6-sonnet +kf6-syntax-highlighting
KF6_CMAKE_OPTIONS:=-DCMAKE_DISABLE_FIND_PACKAGE_EditorConfig=ON

NATIVE_DEV_DEPENDS:=kf6-karchive-dev kf6-kauth-dev kf6-kcodecs-dev kf6-kcolorscheme-dev \
	kf6-kcompletion-dev kf6-kconfig-dev kf6-kconfigwidgets-dev kf6-kcoreaddons-dev kf6-kguiaddons-dev \
	kf6-ki18n-dev kf6-kiconthemes-dev kf6-kio-dev kf6-kparts-dev kf6-ktextwidgets-dev kf6-kwidgetsaddons-dev \
	kf6-kxmlgui-dev kf6-sonnet-dev kf6-syntax-highlighting-dev qt6quick-dev \
	kf6-kbookmarks-dev kf6-kcrash-dev kf6-kdbusaddons-dev kf6-kglobalaccel-dev kf6-kitemviews-dev \
	kf6-kjobwidgets-dev kf6-kservice-dev kf6-kwindowsystem-dev kf6-solid-dev qt6speech-dev
NATIVE_TOOL_DEPENDS:=kf6-kauth

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
