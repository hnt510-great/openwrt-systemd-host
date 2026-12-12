# SPDX-License-Identifier: GPL-2.0-only
#
# Copyright (C) 2006-2021 OpenWrt.org

include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/kernel.mk

PKG_NAME:=grub
PKG_VERSION:=2.12
ifeq ($(or $(NATIVE_KERNEL_TRACK),$(NATIVE_KERNEL_PHASE)),1)
  PKG_RELEASE:=1
else
  PKG_RELEASE:=1
endif

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=@GNU/grub
PKG_HASH:=f3c97391f7c4eaa677a78e090c7e97e6dc47b16f655f04683ebd37bef7fe0faa

PKG_LICENSE:=GPL-3.0-or-later
PKG_CPE_ID:=cpe:/a:gnu:grub2

HOST_BUILD_PARALLEL:=1
ifeq ($(or $(NATIVE_KERNEL_TRACK),$(NATIVE_KERNEL_PHASE)),1)
  PKG_BUILD_DEPENDS:=grub2/host
endif

ifneq ($(BUILD_VARIANT),none)
  PKG_ASLR_PIE:=0
  PKG_SSP:=0
endif

PKG_FLAGS:=nonshared
PKG_BUILD_FLAGS:=no-gc-sections no-lto no-mold

ifeq ($(or $(NATIVE_KERNEL_TRACK),$(NATIVE_KERNEL_PHASE)),1)
include $(INCLUDE_DIR)/host-build.mk
endif
include $(INCLUDE_DIR)/package.mk

# The firmware variants ship bare-metal modules. Linux utilities declare libc.
ifeq ($(or $(NATIVE_KERNEL_TRACK),$(NATIVE_KERNEL_PHASE)),1)
  PKG_DEFAULT_DEPENDS:=
endif

define Package/grub2/Default
  CATEGORY:=Boot Loaders
  SECTION:=boot
  TITLE:=GRand Unified Bootloader ($(2))
  URL:=https://www.gnu.org/software/grub/
  DEPENDS:=@TARGET_$(1)
  VARIANT:=$(2)
endef

Package/grub2=$(call Package/grub2/Default,x86,pc)
Package/grub2-efi=$(call Package/grub2/Default,x86,efi)
Package/grub2-efi-arm=$(call Package/grub2/Default,armsr,efi)
Package/grub2-efi-loongarch64=$(call Package/grub2/Default,loongarch64,efi)

define Package/grub2-editenv
  CATEGORY:=Utilities
  SECTION:=utils
  SUBMENU:=Boot Loaders
  TITLE:=Grub2 Environment editor
  URL:=https://www.gnu.org/software/grub/
  DEPENDS:=@TARGET_x86 +libc +liblzma
  VARIANT:=none
endef

define Package/grub2-editenv/description
	Edit grub2 environment files.
endef

define Package/grub2-bios-setup
  CATEGORY:=Utilities
  SECTION:=utils
  SUBMENU:=Boot Loaders
  TITLE:=Grub2 BIOS boot setup tool
  URL:=https://www.gnu.org/software/grub/
  DEPENDS:=@TARGET_x86 +libc
  VARIANT:=none
endef

define Package/grub2-bios-setup/description
	Set up images to bootable.
endef

ifneq ($(or $(NATIVE_KERNEL_TRACK),$(NATIVE_KERNEL_PHASE)),1)
NATIVE_DEV_DEPENDS/none:=liblzma-dev
NATIVE_EXTRA_ENV += grub_build_mkfont_excuse="don't want fonts"
NATIVE_CONFIGURE_ARGS += \
	--target=x86_64-openwrt-linux-gnu \
	--disable-werror \
	--disable-nls \
	--disable-device-mapper \
	--disable-libzfs \
	--disable-grub-mkfont \
	--with-platform=none
endif

HOST_BUILD_PREFIX := $(STAGING_DIR_HOST)

CONFIGURE_VARS += \
	grub_build_mkfont_excuse="don't want fonts"

CONFIGURE_ARGS += \
	--target=$(REAL_GNU_TARGET_NAME) \
	--disable-werror \
	--disable-nls \
	--disable-device-mapper \
	--disable-libzfs \
	--disable-liblzma \
	--disable-grub-mkfont \
	--with-platform=$(BUILD_VARIANT)

HOST_CONFIGURE_VARS += \
	grub_build_mkfont_excuse="don't want fonts"

HOST_CONFIGURE_ARGS += \
	--disable-grub-mkfont \
	--target=$(REAL_GNU_TARGET_NAME) \
	--sbindir="$(STAGING_DIR_HOST)/bin" \
	--disable-werror \
	--disable-libzfs \
	--disable-nls \
	--with-platform=none

HOST_MAKE_FLAGS += \
	TARGET_RANLIB=$(TARGET_RANLIB) \
	LIBLZMA=$(STAGING_DIR_HOST)/lib/liblzma.a


ifneq ($(BUILD_VARIANT),none)
  TARGET_CFLAGS := $(filter-out -O2 -O3 -fno-plt,$(TARGET_CFLAGS))
  MAKE_PATH := grub-core
  # GRUB modules export ELF symbols. Linux module stripping localizes them
  # and makes dependencies such as loadenv -> disk impossible to resolve.
  RSTRIP:=:
endif

ifeq ($(CONFIG_arm),y)
  TARGET_CFLAGS := $(filter-out -mfloat-abi=hard,$(TARGET_CFLAGS))
endif

define Host/Configure
	$(SED) 's,(RANLIB),(TARGET_RANLIB),' $(HOST_BUILD_DIR)/grub-core/Makefile.in
	$(Host/Configure/Default)
endef

define Package/grub2/install
	$(if $(CONFIG_OPENWRT_KERNEL_UPGRADE),$(INSTALL_DIR) $(1)/usr/share/openwrt-kernel/grub/i386-pc; $(CP) $(PKG_BUILD_DIR)/grub-core/*.mod $(PKG_BUILD_DIR)/grub-core/*.lst $(1)/usr/share/openwrt-kernel/grub/i386-pc/)
	$(INSTALL_DIR) $(STAGING_DIR_IMAGE)/grub2
	$(CP) $(PKG_BUILD_DIR)/grub-core/boot.img $(STAGING_DIR_IMAGE)/grub2/
	$(CP) $(PKG_BUILD_DIR)/grub-core/cdboot.img $(STAGING_DIR_IMAGE)/grub2/
	sed 's#msdos1#gpt1#g' ./files/grub-early.cfg >$(PKG_BUILD_DIR)/grub-early.cfg
	$(STAGING_DIR_HOST)/bin/grub-mkimage \
		-d $(PKG_BUILD_DIR)/grub-core \
		-p /boot/grub \
		-O i386-pc \
		-c $(PKG_BUILD_DIR)/grub-early.cfg \
		-o $(STAGING_DIR_IMAGE)/grub2/gpt-core.img \
		at_keyboard biosdisk boot chain configfile fat linux ls part_gpt reboot search serial test vga
	$(STAGING_DIR_HOST)/bin/grub-mkimage \
		-d $(PKG_BUILD_DIR)/grub-core \
		-p /boot/grub \
		-O i386-pc \
		-c ./files/grub-early.cfg \
		-o $(STAGING_DIR_IMAGE)/grub2/generic-core.img \
		at_keyboard biosdisk boot chain configfile ext2 linux ls part_msdos reboot search serial test vga
	$(STAGING_DIR_HOST)/bin/grub-mkimage \
		-d $(PKG_BUILD_DIR)/grub-core \
		-p /boot/grub \
		-O i386-pc \
		-c ./files/grub-early.cfg \
		-o $(STAGING_DIR_IMAGE)/grub2/eltorito.img \
		at_keyboard biosdisk boot chain configfile iso9660 linux ls part_msdos reboot search serial test vga
	$(STAGING_DIR_HOST)/bin/grub-mkimage \
		-d $(PKG_BUILD_DIR)/grub-core \
		-p /boot/grub \
		-O i386-pc \
		-c ./files/grub-early.cfg \
		-o $(STAGING_DIR_IMAGE)/grub2/legacy-core.img \
		biosdisk boot chain configfile ext2 linux ls part_msdos reboot search serial vga
	$(CP) $(PKG_BUILD_DIR)/grub-core/boot_hybrid.img $(STAGING_DIR_IMAGE)/grub2/
	$(STAGING_DIR_HOST)/bin/grub-mkimage -d $(PKG_BUILD_DIR)/grub-core -p /boot/grub -O i386-pc-eltorito -o $(STAGING_DIR_IMAGE)/grub2/installer-eltorito.img biosdisk iso9660 part_msdos part_gpt configfile linux normal search search_fs_uuid search_fs_file serial terminal test echo boot ls reboot vga at_keyboard

endef

define Package/grub2-efi/install
	$(if $(CONFIG_OPENWRT_KERNEL_UPGRADE),$(INSTALL_DIR) $(1)/usr/share/openwrt-kernel/grub/$(CONFIG_ARCH)-efi; $(CP) $(PKG_BUILD_DIR)/grub-core/*.mod $(PKG_BUILD_DIR)/grub-core/*.lst $(1)/usr/share/openwrt-kernel/grub/$(CONFIG_ARCH)-efi/)
	sed 's#msdos1#gpt1#g' ./files/grub-early.cfg >$(PKG_BUILD_DIR)/grub-early.cfg
	$(STAGING_DIR_HOST)/bin/grub-mkimage \
		-d $(PKG_BUILD_DIR)/grub-core \
		-p /boot/grub \
		-O $(CONFIG_ARCH)-efi \
		-c $(PKG_BUILD_DIR)/grub-early.cfg \
		-o $(STAGING_DIR_IMAGE)/grub2/boot$(if $(CONFIG_x86_64),x64,ia32).efi \
		at_keyboard boot chain configfile fat linux ls part_gpt reboot search search_label serial test efi_gop efi_uga
	$(STAGING_DIR_HOST)/bin/grub-mkimage \
		-d $(PKG_BUILD_DIR)/grub-core \
		-p /boot/grub \
		-O $(CONFIG_ARCH)-efi \
		-c ./files/grub-early.cfg \
		-o $(STAGING_DIR_IMAGE)/grub2/iso-boot$(if $(CONFIG_x86_64),x64,ia32).efi \
		boot chain configfile fat iso9660 linux ls part_msdos part_gpt reboot serial test efi_gop efi_uga
	$(if $(CONFIG_x86_64),$(STAGING_DIR_HOST)/bin/grub-mkimage -d $(PKG_BUILD_DIR)/grub-core -p /boot/grub -O x86_64-efi -o $(STAGING_DIR_IMAGE)/grub2/installer-bootx64.efi fat iso9660 part_msdos part_gpt configfile linux normal search search_fs_uuid search_fs_file serial terminal test echo boot ls reboot efi_gop efi_uga at_keyboard)

endef

define Package/grub2-efi-arm/install
	$(INSTALL_DIR) $(STAGING_DIR_IMAGE)/grub2
	cp ./files/grub-early-gpt.cfg $(PKG_BUILD_DIR)/grub-early.cfg
	$(STAGING_DIR_HOST)/bin/grub-mkimage \
		-d $(PKG_BUILD_DIR)/grub-core \
		-p /boot/grub \
		-O arm$(if $(CONFIG_aarch64),64,)-efi \
		-c $(PKG_BUILD_DIR)/grub-early.cfg \
		-o $(STAGING_DIR_IMAGE)/grub2/boot$(if $(CONFIG_aarch64),aa64,arm).efi \
		boot chain configfile fat linux ls part_gpt part_msdos reboot search \
		search_fs_uuid search_label serial efi_gop lsefi minicmd ext2
	$(STAGING_DIR_HOST)/bin/grub-mkimage \
		-d $(PKG_BUILD_DIR)/grub-core \
		-p /boot/grub \
		-O arm$(if $(CONFIG_aarch64),64,)-efi \
		-c ./files/grub-early.cfg \
		-o $(STAGING_DIR_IMAGE)/grub2/iso-bootaa$(if $(CONFIG_aarch64),aa64,arm).efi \
		boot chain configfile fat iso9660 linux ls lsefi minicmd part_msdos part_gpt \
		reboot serial test efi_gop
endef

define Package/grub2-efi-loongarch64/install
	$(INSTALL_DIR) $(STAGING_DIR_IMAGE)/grub2
	cp ./files/grub-early-gpt.cfg $(PKG_BUILD_DIR)/grub-early.cfg
	$(STAGING_DIR_HOST)/bin/grub-mkimage \
		-d $(PKG_BUILD_DIR)/grub-core \
		-p /boot/grub \
		-O loongarch64-efi \
		-c $(PKG_BUILD_DIR)/grub-early.cfg \
		-o $(STAGING_DIR_IMAGE)/grub2/bootloongarch64.efi \
		boot chain configfile fat linux ls lsefi minicmd part_gpt part_msdos reboot search \
		search_fs_uuid search_label serial efi_gop all_video gfxterm ext2
endef


define Package/grub2-editenv/install
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/grub-editenv $(1)/usr/sbin/
endef

define Package/grub2-bios-setup/install
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/grub-bios-setup $(1)/usr/sbin/
endef

ifeq ($(or $(NATIVE_KERNEL_TRACK),$(NATIVE_KERNEL_PHASE)),1)
$(eval $(call HostBuild))
endif
$(eval $(call BuildPackage,grub2))
$(eval $(call BuildPackage,grub2-efi))
$(eval $(call BuildPackage,grub2-efi-arm))
$(eval $(call BuildPackage,grub2-efi-loongarch64))
$(eval $(call BuildPackage,grub2-editenv))
$(eval $(call BuildPackage,grub2-bios-setup))
