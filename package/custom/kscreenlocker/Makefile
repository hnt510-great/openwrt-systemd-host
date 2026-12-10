include $(TOPDIR)/rules.mk

PKG_NAME:=kscreenlocker
PKG_VERSION:=6.8.4
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/plasma/6.8.4/
PKG_HASH:=e8fac565c4d97a2805ebb89991f8fc67329bad74f4999cb3c722fe5848875393
PKG_LICENSE:=GPL-2.0-or-later LGPL-2.1-or-later

KF6_SUBMENU:=KDE Plasma 6
KF6_PACKAGE_TITLE:=KScreenLocker
KF6_DEPENDS:=+qt6base-dbus +qt6base-widgets +qt6quick +kf6-kcrash +kf6-kcmutils +kf6-kio +kf6-kglobalaccel +kf6-ki18n +kf6-kidletime +kf6-knotifications +kf6-solid +kf6-kwindowsystem +kf6-kxmlgui +kf6-ksvg +libplasma +layer-shell-qt +libkscreen +libpam +libxcb +libxcb-keysyms

NATIVE_DEV_DEPENDS:=kf6-kcmutils-dev kf6-kcrash-dev kf6-kglobalaccel-dev kf6-ki18n-dev kf6-kidletime-dev \
	kf6-kio-dev kf6-knotifications-dev kf6-ksvg-dev kf6-kwindowsystem-dev kf6-kxmlgui-dev kf6-solid-dev \
	layer-shell-qt-dev libkscreen-dev libpam-dev libplasma-dev libwayland-dev libxcb-dev libxcb-keysyms-dev \
	qt6quick-dev wayland-protocols-dev \
	kf6-kcoreaddons-dev \
	kf6-karchive-dev kf6-kbookmarks-dev kf6-kcodecs-dev kf6-kcolorscheme-dev kf6-kcompletion-dev \
	kf6-kconfigwidgets-dev kf6-kdbusaddons-dev kf6-kguiaddons-dev kf6-kiconthemes-dev \
	kf6-kitemviews-dev kf6-kjobwidgets-dev kf6-kservice-dev kf6-kwidgetsaddons-dev
NATIVE_TOOL_DEPENDS:=kf6-kconfig-dev wayland-scanner

NATIVE_DEV_DEPENDS+=kf6-kirigami-dev kf6-kpackage-dev liblcms2-dev qt6svg-dev qt6waylandclient-dev

include $(INCLUDE_DIR)/kf6-package.mk

define Package/kscreenlocker/conffiles
/etc/pam.d/kde
endef

define Package/kscreenlocker/install
	[ ! -d $(PKG_INSTALL_DIR)/usr ] || $(CP) $(PKG_INSTALL_DIR)/usr $(1)/
	[ ! -d $(PKG_INSTALL_DIR)/etc ] || $(CP) $(PKG_INSTALL_DIR)/etc $(1)/
	$(INSTALL_DIR) $(1)/etc/pam.d
	$(INSTALL_DATA) ./files/kde.pam $(1)/etc/pam.d/kde
	$(RM) -r $(1)/usr/include $(1)/usr/lib/cmake $(1)/usr/lib/pkgconfig \
		$(1)/usr/share/doc $(1)/usr/share/man
	find $(1) -type f \( -name '*.a' -o -name '*.la' \) -delete
endef

$(eval $(call BuildPackage,$(PKG_NAME)))
