# SPDX-License-Identifier: GPL-2.0-only
# Packaging only. Keep build inputs in gcc-addon.mk.
ifdef GCC_ADDON
  GCC_ADDON_PEER:=$(if $(filter cobol,$(GCC_ADDON)),gcc-cobol-frontend,gcc-plugin-$(GCC_ADDON))
endif

# Resolve each pin once when parsing the packaging rules, even on a warm
# build. The .version stamps contain ABI suffixes, not APK releases.
gcc_addon_pin = $(if $(filter 1,$(words $(2))),$(1) (=$(patsubst $(1)-%.apk,%,$(2))),\
	$(error $(PKG_NAME) requires exactly one $(1)-$(PKG_VERSION)-r*.apk in $(NATIVE_REPO_DIR), found $(words $(2))))
gcc_addon_dep = $(call gcc_addon_pin,$(1),$(notdir $(wildcard $(NATIVE_REPO_DIR)/$(1)-$(PKG_VERSION)-r*.apk)))
ifeq ($(DUMP)$(PKG_INPUTS_ONLY),)
  ifneq ($(filter-out clean clean-build force-clean-build download prepare refresh,$(or $(MAKECMDGOALS),all)),)
    GCC_ADDON_PINS:=$(call gcc_addon_dep,gcc), $(call gcc_addon_dep,$(GCC_ADDON_PEER))
  endif
endif

ifdef GCC_ADDON
define Package/gcc-addon
  SECTION:=devel
  CATEGORY:=Development
  URL:=https://gcc.gnu.org/
  DEPENDS:=@GCC_USE_VERSION_16 +gcc $(if $(GCC_DEVICE),+libgmp +libmpfr +libmpc)
  EXTRA_DEPENDS:=$(GCC_ADDON_PINS)
endef
endif
