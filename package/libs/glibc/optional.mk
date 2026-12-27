# SPDX-License-Identifier: GPL-2.0-only
# Signed separately from the compiler root using the original glibc installation.

GLIBC_LOCALE_RELEASE:=$(or $(NATIVE_LOCALE_RELEASE),3)
GLIBC_GETENT_RELEASE:=$(or $(NATIVE_GETENT_RELEASE),3)

define Package/glibc-getent
$(call Package/glibc/Default)
  SECTION:=utils
  CATEGORY:=Utilities
  VERSION:=$(PKG_VERSION)_p3-r$(GLIBC_GETENT_RELEASE)
  TITLE:=glibc name service database query utility
  DEPENDS:=+libc
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/glibc-getent/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/getent $(1)/usr/bin/getent
endef

define Package/libc-static
$(call Package/glibc/Default)
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=C library static archives (libc.a, libresolv.a)
  DEPENDS:=+libc-dev
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/libc-static/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libc.a $(1)/usr/lib/
	if [ -f "$(PKG_INSTALL_DIR)/usr/lib/libresolv.a" ]; then \
		$(CP) $(PKG_INSTALL_DIR)/usr/lib/libresolv.a $(1)/usr/lib/; \
	fi
endef

define Package/ldd
$(call Package/glibc/Default)
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=LDD trace utility
  DEPENDS:=+libc +bash
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/ldd/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/ldd $(1)/usr/bin/ldd
	sed -i 's,^#!.*,#!/bin/sh,' $(1)/usr/bin/ldd
endef

define Package/glibc-locale-utf8
$(call Package/glibc/Default)
  CATEGORY:=Libraries
  VERSION:=$(PKG_VERSION)_p2-r$(GLIBC_LOCALE_RELEASE)
  TITLE:=UTF-8 locale data for C, English and Simplified Chinese
  DEPENDS:=+libc
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/glibc-locale-utf8/install
	$(INSTALL_DIR) $(1)/usr/lib/locale
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/locale/. $(1)/usr/lib/locale/
	$(LN) en_US.utf8 $(1)/usr/lib/locale/en_us.utf8
endef

define Package/glibc-extra-libs
$(call Package/glibc/Default)
  CATEGORY:=Libraries
  TITLE:=Additional glibc shared libraries for distro compatibility
  DEPENDS:=+libc
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/glibc-extra-libs/install
	$(INSTALL_DIR) $(1)/usr/lib
	for f in libBrokenLocale.so.* libc_malloc_debug.so.* libmemusage.so libnss_compat.so.* libnss_db.so.* libnss_hesiod.so.* libpcprofile.so; do \
		for p in $(PKG_INSTALL_DIR)/usr/lib/$$$$f; do \
			if [ -e "$$$$p" ] || [ -L "$$$$p" ]; then \
				$(CP) "$$$$p" $(1)/usr/lib/; \
			fi; \
		done; \
	done
endef

$(eval $(call BuildPackage,glibc-getent))
$(eval $(call BuildPackage,libc-static))
$(eval $(call BuildPackage,ldd))
$(eval $(call BuildPackage,glibc-locale-utf8))
$(eval $(call BuildPackage,glibc-extra-libs))

ifdef GLIBC32_FLAGS
define Package/libc32
$(call Package/glibc/Default)
  TITLE:=GNU C Library for i686
  DEPENDS:=@GCC_USE_VERSION_16 +libc +lib32-gcc1
endef

define Package/libc32-dev
$(call Package/glibc/Default)
  TITLE:=GNU C Library i686 development files
  DEPENDS:=@GCC_USE_VERSION_16 +libc32 +libc-dev
  EXTRA_DEPENDS:=libc32 (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/libc32/install
	$(INSTALL_DIR) $(1)/usr/lib32 $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/i686/usr/lib32/*.so.* $(1)/usr/lib32/
	$(CP) $(PKG_INSTALL_DIR)/i686/lib/ld-linux.so.2 $(1)/usr/lib32/
	ln -s ../lib32/ld-linux.so.2 $(1)/usr/lib/ld-linux.so.2
endef

define Package/libc32-dev/install
	$(INSTALL_DIR) $(1)/usr/lib32 $(1)/usr/include/gnu
	$(CP) $(PKG_INSTALL_DIR)/i686/usr/lib32/*.o $(PKG_INSTALL_DIR)/i686/usr/lib32/*.a $(PKG_INSTALL_DIR)/i686/usr/lib32/*.so $(1)/usr/lib32/
	$(CP) $(PKG_INSTALL_DIR)/i686/usr/include/gnu/{stubs,lib-names}-32.h $(1)/usr/include/gnu/
endef

$(eval $(call BuildPackage,libc32))
$(eval $(call BuildPackage,libc32-dev))
endif
