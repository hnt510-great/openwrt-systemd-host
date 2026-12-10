# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=native-build-deps
PKG_VERSION:=1
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/native-build-deps
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Common native application build dependencies
  DEPENDS:=+gcc +binutils +make +pkgconf +libc-dev +linux-uapi-headers 	+glibc-gconv +glibc-getent +glibc-locale-utf8 +ldconfig +ldd +libthread-db 	+native-libs-dev +kernel-dev-headers 	+bash +coreutils +findutils +sed +grep +gawk +diffutils +patch +tar 	+gzip +bzip2 +xz +lz4 +zstd +bc +less +which +file +elfutils 	+blkid +column +fdisk +flock +getopt +hexdump +logger +lsblk +mount-utils 	+rev +setsid +taskset +uuidgen +openssl-util +sqlite3-cli 	+m4 +bison +flex +gperf +nasm +autoconf +autoconf-archive +automake 	+missing-macros +libtool +gettext-tools +cmake +ninja +meson +perl +python3 	+python3-build +python3-flit-core +python3-installer +python3-packaging 	+python3-pyproject-hooks +python3-setuptools +python3-wheel 	+python3-jinja2 +python3-markupsafe
endef

define Package/native-build-deps/description
  Selects the native C/C++ toolchain, kernel headers, development libraries,
  GNU utilities, build systems, and Perl and Python packaging tools.
endef

define Build/Compile
endef

define Package/native-build-deps/install
	:
endef

$(eval $(call BuildPackage,native-build-deps))
