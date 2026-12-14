include $(TOPDIR)/rules.mk

PKG_NAME:=kf6-attica
PKG_VERSION:=6.33.0
PKG_RELEASE:=1
PKG_SOURCE:=attica-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.33/
PKG_HASH:=39f251ff86e4986ed939e1a94fed8dd5ed026250703bb42812203e260a120e57
PKG_LICENSE:=LGPL-2.1-or-later

KF6_TITLE:=Attica
KF6_DEPENDS:=+qt6base-core +qt6base-network

include $(INCLUDE_DIR)/kf6-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))
