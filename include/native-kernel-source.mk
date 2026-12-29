# SPDX-License-Identifier: GPL-2.0-only
# Loaded after a selected external module recipe in the isolated kernel phase.
# Use the normal download, unpack and patch rules, never its userspace targets.
ifneq ($(NATIVE_KERNEL_PHASE),1)
  $(error External sources require the native kernel phase)
endif
ifeq ($(filter $(abspath $(NATIVE_SOURCE_DIR))/%,$(abspath $(PKG_BUILD_DIR))),)
  $(error External source tree must be inside $(NATIVE_SOURCE_DIR))
endif
ifeq ($(strip $(PKG_SOURCE)),)
  $(error Missing archive name for $(PKG_NAME))
endif
ifneq ($(strip $(USE_SOURCE_DIR)$(USE_GIT_SRC)$(QUILT)$(PKG_SKIP_DOWNLOAD)),)
  $(error External drivers require a verified source archive)
endif

.PHONY: native-source-check native-kernel-source
native-source-check: $(DL_DIR)/$(PKG_SOURCE)
	@printf '%s  %s\n' '$(if $(filter git,$(PKG_SOURCE_PROTO)),$(PKG_MIRROR_HASH),$(PKG_HASH))' '$<' | sha256sum --check --strict -

$(STAMP_PREPARED): native-source-check
native-kernel-source: $(STAMP_PREPARED)
	@printf '%s\n' '$(abspath $(PKG_BUILD_DIR))' '$(PKG_VERSION)' '$(PKG_UPSTREAM_VERSION)' > "$(NATIVE_SOURCE_DIR)/source.info"
