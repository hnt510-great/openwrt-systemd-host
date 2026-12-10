include $(TOPDIR)/rules.mk

PKG_NAME:=glibc-distro-compat
# This integration follows the glibc version distributed by the native build.
PKG_VERSION:=$(shell sed -n 's/^PKG_VERSION:=//p' $(TOPDIR)/toolchain/glibc/source.mk)_p3
PKG_RELEASE:=1
PKG_LICENSE:=LGPL-2.1-or-later

include $(INCLUDE_DIR)/package.mk

define Package/glibc-distro-compat
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=Common x86_64 glibc libraries and path compatibility
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +glibc-extra-libs +libc-dev \
	+libgcc +libatomic +libstdcpp +libpthread +librt +libthread-db +libcrypt-compat-dev
endef

define Package/glibc-distro-compat/description
  Adds Debian-style multiarch paths and linker names alongside the native
  glibc runtime modules and development files.
endef

define Build/Compile
endef

define Package/glibc-distro-compat/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(LN) . $(1)/usr/lib/x86_64-linux-gnu
	$(LN) libBrokenLocale.so.1 $(1)/usr/lib/libBrokenLocale.so
	$(LN) libc_malloc_debug.so.0 $(1)/usr/lib/libc_malloc_debug.so
	$(LN) libnss_compat.so.2 $(1)/usr/lib/libnss_compat.so
	$(LN) libnss_db.so.2 $(1)/usr/lib/libnss_db.so
	$(LN) libnss_hesiod.so.2 $(1)/usr/lib/libnss_hesiod.so
endef

$(eval $(call BuildPackage,glibc-distro-compat))
