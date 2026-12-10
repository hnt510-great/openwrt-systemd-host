# GNOME Meson custom targets use the signed native Rust toolchain and the
# vendored, locked inputs carried by the source archive.
include $(INCLUDE_DIR)/rust-values.mk

NATIVE_TOOL_DEPENDS += rust cargo rust-std
PKG_FILE_DEPENDS += $(INCLUDE_DIR)/gnome-rust.mk
MESON_ARGS += -Db_lto=false
NATIVE_EXTRA_ENV += CARGO_PROFILE_RELEASE_LTO=false
