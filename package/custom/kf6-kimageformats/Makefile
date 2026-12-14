include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-kimageformats
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=kimageformats-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=e6d25e98bf638b709671d1668daf117b6217ea653147f863954edef1f93a1f03
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=KImageFormats
KF6_DEPENDS:=+qt6base-gui +qt6base-widgets +qt6base-printsupport +kf6-karchive
KF6_CMAKE_OPTIONS:=-DKIMAGEFORMATS_HEIF=OFF -DKIMAGEFORMATS_JXL=OFF -DKIMAGEFORMATS_RAW=OFF -DCMAKE_DISABLE_FIND_PACKAGE_OpenEXR=ON

NATIVE_DEV_DEPENDS:=kf6-karchive-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
