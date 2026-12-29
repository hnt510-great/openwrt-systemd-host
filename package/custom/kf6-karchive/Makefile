include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-karchive
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=karchive-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=0d084f20f3977f3cb94aa2cceb49204178fe65bd273ac0339e784b66cec5ef59
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Archive
KF6_DEPENDS:=+qt6base-core +zlib +libbz2 +libzstd +liblzma +libopenssl

NATIVE_DEV_DEPENDS:=libbz2-dev libzstd-dev liblzma-dev libopenssl-dev zlib-dev

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
