# SPDX-License-Identifier: GPL-2.0-only

GCC_VERSION:=$(call qstrip,$(CONFIG_GCC_VERSION))
PKG_VERSION:=$(firstword $(subst +, ,$(GCC_VERSION)))
GCC_MAJOR_VERSION:=$(word 1,$(subst ., ,$(PKG_VERSION)))
GCC_DIR:=$(PKG_NAME)-$(PKG_VERSION)

PKG_SOURCE_URL:=@GNU/gcc/gcc-$(PKG_VERSION)
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
ifeq ($(PKG_VERSION),13.4.0)
  PKG_HASH:=9c4ce6dbb040568fdc545588ac03c5cbc95a8dbf0c7aa490170843afb59ca8f5
endif

ifeq ($(PKG_VERSION),14.4.0)
  PKG_HASH:=752b6f567beac83159c77a7680b1316bdd784738bff9a9d070112c09da90f6d9
endif

ifeq ($(PKG_VERSION),15.3.0)
  PKG_HASH:=fa59c1beef8995f27c4d71c1df227587189315d3e6faff1bb4306e61b0c530eb
endif

ifeq ($(PKG_VERSION),16.2.1)
  # The tarball is a signed SRPM member. Never try the GNU download rule.
  PKG_SOURCE_URL:=
  gcc16_source:=$(shell python3 -B $(TOPDIR)/scripts/native-gcc16.py source)
  PKG_SOURCE:=$(word 1,$(gcc16_source))
  PKG_HASH:=$(word 2,$(gcc16_source))
  ifeq ($(PKG_HASH),)
    $(error Missing Fedora GCC source lock)
  endif
  ifeq ($(NATIVE_BUILD),1)
    include $(CURDIR)/gcc16.mk
  endif
endif
