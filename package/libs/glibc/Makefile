# SPDX-License-Identifier: GPL-2.0-only
#
# Native glibc 2.44 build and split packaging for x86_64 NATIVE_BUILD=1 (M2+).
# All BuildPackage evaluations are strictly gated on NATIVE_BUILD=1 so regular
# cross-builds and DUMP=1 metadata scans see zero duplicate package definitions.

include $(TOPDIR)/rules.mk

include $(TOPDIR)/toolchain/glibc/source.mk

PKG_RELEASE:=$(or $(NATIVE_PKG_RELEASE),2)

PKG_LICENSE:=LGPL-2.1-or-later
PKG_LICENSE_FILES:=COPYING.LIB
PKG_CPE_ID:=cpe:/a:gnu:glibc

PATCH_DIR:=$(TOPDIR)/toolchain/glibc/patches
GLIBC_NSSWITCH:=$(TOPDIR)/package/libs/toolchain/glibc-files/etc/nsswitch.conf
PKG_FILE_DEPENDS:=$(GLIBC_NSSWITCH)
NATIVE_INPUT_FILES:=$(GLIBC_NSSWITCH)

include $(INCLUDE_DIR)/package.mk

ifeq ($(NATIVE_BUILD),1)

PKG_DEFAULT_DEPENDS:=
NATIVE_FLAGS_PROFILE:=glibc
NATIVE_BUILD_DIR:=$(PKG_BUILD_DIR)-build
NATIVE_RO_SRC:=1

GLIBC_RUNTIME_VERSION:=$(PKG_VERSION)-r$(PKG_RELEASE)
GLIBC_GCONV_RELEASE:=$(or $(NATIVE_GCONV_RELEASE),2)
GLIBC_LOCALE_RELEASE:=$(or $(NATIVE_LOCALE_RELEASE),2)
GLIBC_GETENT_RELEASE:=$(or $(NATIVE_GETENT_RELEASE),2)

define Package/glibc/Default
  SECTION:=libs
  CATEGORY:=Base system
  URL:=https://www.gnu.org/software/libc/
  VERSION:=$(GLIBC_RUNTIME_VERSION)
endef

define Package/libc
$(call Package/glibc/Default)
  TITLE:=C library (native glibc)
  DEPENDS:=+libgcc
endef

define Package/libc-dev
$(call Package/glibc/Default)
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=C library development headers, CRT objects, and linker scripts
  DEPENDS:=+libc +libpthread +librt +linux-uapi-headers
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/libc-static
$(call Package/glibc/Default)
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=C library static archives (libc.a, libresolv.a)
  DEPENDS:=+libc-dev
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/libpthread
$(call Package/glibc/Default)
  TITLE:=POSIX thread library
  DEPENDS:=+libc
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/librt
$(call Package/glibc/Default)
  TITLE:=POSIX.1b RealTime extension library
  DEPENDS:=+libc +libpthread
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/libthread-db
$(call Package/glibc/Default)
  TITLE:=POSIX thread library debugging support
  DEPENDS:=+libc
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/glibc-gconv
$(call Package/glibc/Default)
  CATEGORY:=Libraries
  VERSION:=$(PKG_VERSION)_p1-r$(GLIBC_GCONV_RELEASE)
  TITLE:=glibc character conversion modules
  DEPENDS:=+libc
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/ldd
$(call Package/glibc/Default)
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=LDD trace utility
  DEPENDS:=+libc +bash
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/ldconfig
$(call Package/glibc/Default)
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Shared library path configuration
  DEPENDS:=+libc
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/glibc-getent
$(call Package/glibc/Default)
  SECTION:=utils
  CATEGORY:=Utilities
  VERSION:=$(PKG_VERSION)_p3-r$(GLIBC_GETENT_RELEASE)
  TITLE:=glibc name service database query utility
  DEPENDS:=+libc
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/glibc-locale-utf8
$(call Package/glibc/Default)
  CATEGORY:=Libraries
  VERSION:=$(PKG_VERSION)_p2-r$(GLIBC_LOCALE_RELEASE)
  TITLE:=UTF-8 locale data for C, English and Simplified Chinese
  DEPENDS:=+libc
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Package/glibc-extra-libs
$(call Package/glibc/Default)
  CATEGORY:=Libraries
  TITLE:=Additional glibc shared libraries for distro compatibility
  DEPENDS:=+libc
  EXTRA_DEPENDS:=libc (=$(GLIBC_RUNTIME_VERSION))
endef

define Build/Configure
	rm -rf $(NATIVE_BUILD_DIR)
	mkdir -p $(NATIVE_BUILD_DIR)
	$(NATIVE_PKG_RUN) --script ' \
		libc_cv_with_fp=yes \
		libc_cv_slibdir=/usr/lib \
		libc_cv_rtlddir=/lib64 \
		use_ldconfig=no \
		/work/src/configure \
			--build=x86_64-openwrt-linux-gnu \
			--host=x86_64-openwrt-linux-gnu \
			--prefix=/usr \
			--libdir=/usr/lib \
			--sysconfdir=/etc \
			--with-headers=/usr/include \
			--enable-kernel=6.12.0 \
			--enable-stack-protector=yes \
			--enable-bind-now \
			--enable-fortify-source=1 \
			--enable-add-ons \
			--disable-profile \
			--disable-werror \
			--without-gd \
			--without-cvs'
endef

define Build/Compile
	$(NATIVE_PKG_RUN) -- /usr/bin/make -j$(NATIVE_JOBS)
endef

define Build/Install
	rm -rf $(PKG_INSTALL_DIR)
	mkdir -p $(PKG_INSTALL_DIR)
	$(NATIVE_PKG_RUN) -- /usr/bin/make DESTDIR=/work/destdir install
	$(NATIVE_PKG_RUN) --script ' \
		mkdir -p /work/destdir/usr/lib/locale; \
		for spec in C:C.utf8 en_US:en_US.utf8 zh_CN:zh_CN.utf8; do \
			I18NPATH=/work/destdir/usr/share/i18n \
			GCONV_PATH=/work/destdir/usr/lib/gconv \
			/work/destdir/lib64/ld-linux-x86-64.so.2 \
				--library-path /work/destdir/usr/lib \
				/work/destdir/usr/bin/localedef --no-archive \
				-i "$$$${spec%:*}" -f UTF-8 \
				"/work/destdir/usr/lib/locale/$$$${spec#*:}" || exit 1; \
		done'
	sed -i -e 's,/usr/lib/,,g' -e 's,/lib64/,,g' -e 's,/lib/,,g' \
		$(PKG_INSTALL_DIR)/usr/lib/libc.so $(PKG_INSTALL_DIR)/usr/lib/libm.so \
		$(PKG_INSTALL_DIR)/usr/lib/libm.a
	grep -Eq 'GROUP[[:space:]]*\([[:space:]]*libc\.so\.6[[:space:]]+libc_nonshared\.a[[:space:]]+AS_NEEDED[[:space:]]*\([[:space:]]*ld-linux-x86-64\.so\.2[[:space:]]*\)[[:space:]]*\)' \
		$(PKG_INSTALL_DIR)/usr/lib/libc.so
endef

define Package/libc/install
	mkdir -p $(STAGING_DIR)
	echo $(GLIBC_RUNTIME_VERSION) > $(STAGING_DIR)/libc.version
	$(INSTALL_DIR) $(1)/etc $(1)/usr/lib
	$(CP) $(GLIBC_NSSWITCH) $(1)/etc/nsswitch.conf
	$(if $(CONFIG_OPENWRT_SYSTEMD),sed -i -e 's/^passwd:files/passwd: files systemd/' -e 's/^group:files/group: files systemd/' -e 's/^shadow:files/shadow: files systemd/' $(1)/etc/nsswitch.conf)
	$(CP) $(PKG_INSTALL_DIR)/lib64/ld-linux-x86-64.so.2 $(1)/usr/lib/
	for lib in libc libm libmvec libanl libdl libnsl libnss_dns libnss_files libresolv libutil; do \
		for f in $(PKG_INSTALL_DIR)/usr/lib/$$$$lib.so.*; do \
			if [ -e "$$$$f" ] || [ -L "$$$$f" ]; then \
				$(CP) "$$$$f" $(1)/usr/lib/; \
			fi; \
		done; \
	done
endef

define Package/libc-dev/install
	$(INSTALL_DIR) $(1)/usr/include $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/include/. $(1)/usr/include/
	rm -rf $(1)/usr/include/asm $(1)/usr/include/asm-generic \
		$(1)/usr/include/drm $(1)/usr/include/linux \
		$(1)/usr/include/misc $(1)/usr/include/mtd \
		$(1)/usr/include/rdma \
		$(1)/usr/include/sound $(1)/usr/include/video \
		$(1)/usr/include/xen $(1)/usr/include/crypt.h \
		$(1)/usr/include/c++
	for f in $(PKG_INSTALL_DIR)/usr/lib/*crt*.o; do \
		if [ -e "$$$$f" ]; then \
			$(CP) "$$$$f" $(1)/usr/lib/; \
		fi; \
	done
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libc_nonshared.a $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libc.so $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libm.so $(1)/usr/lib/
	for f in libm.a libm-$(PKG_VERSION).a libmvec.a libmvec_nonshared.a; do \
		if [ -e "$(PKG_INSTALL_DIR)/usr/lib/$$$$f" ]; then \
			$(CP) "$(PKG_INSTALL_DIR)/usr/lib/$$$$f" $(1)/usr/lib/; \
		fi; \
	done
	for stub in libpthread.a libdl.a librt.a libutil.a libanl.a; do \
		printf '!<arch>\n' > "$(1)/usr/lib/$$$$stub"; \
	done
	for link in libanl.so libdl.so libmvec.so libnsl.so libnss_dns.so libnss_files.so libpthread.so libresolv.so librt.so libthread_db.so libutil.so; do \
		if [ -L "$(PKG_INSTALL_DIR)/usr/lib/$$$$link" ]; then \
			$(CP) "$(PKG_INSTALL_DIR)/usr/lib/$$$$link" $(1)/usr/lib/; \
		fi; \
	done
endef

define Package/libpthread/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libpthread.so.* $(1)/usr/lib/
endef

define Package/librt/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/librt.so.* $(1)/usr/lib/
endef

define Package/libthread-db/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libthread_db.so.* $(1)/usr/lib/
endef

define Package/glibc-gconv/install
	$(INSTALL_DIR) $(1)/usr/lib/gconv
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/gconv/. $(1)/usr/lib/gconv/
endef

define Package/ldd/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/ldd $(1)/usr/bin/ldd
	sed -i 's,^#!.*,#!/bin/sh,' $(1)/usr/bin/ldd
endef

define Package/ldconfig/install
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/sbin/ldconfig $(1)/usr/sbin/ldconfig
endef

define Package/glibc-getent/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/getent $(1)/usr/bin/getent
endef

define Package/glibc-locale-utf8/install
	$(INSTALL_DIR) $(1)/usr/lib/locale
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/locale/. $(1)/usr/lib/locale/
	$(LN) en_US.utf8 $(1)/usr/lib/locale/en_us.utf8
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

define Package/libc-static/install
	$(INSTALL_DIR) $(1)/usr/lib
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libc.a $(1)/usr/lib/
	if [ -f "$(PKG_INSTALL_DIR)/usr/lib/libresolv.a" ]; then \
		$(CP) $(PKG_INSTALL_DIR)/usr/lib/libresolv.a $(1)/usr/lib/; \
	fi
endef

$(eval $(call BuildPackage,libc))
$(eval $(call BuildPackage,libpthread))
$(eval $(call BuildPackage,librt))
$(eval $(call BuildPackage,libthread-db))
$(eval $(call BuildPackage,libc-dev))
$(eval $(call BuildPackage,libc-static))
$(eval $(call BuildPackage,glibc-gconv))
$(eval $(call BuildPackage,ldd))
$(eval $(call BuildPackage,ldconfig))
$(eval $(call BuildPackage,glibc-getent))
$(eval $(call BuildPackage,glibc-locale-utf8))
$(eval $(call BuildPackage,glibc-extra-libs))

endif # NATIVE_BUILD=1
