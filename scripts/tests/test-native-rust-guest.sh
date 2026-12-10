#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Run inside a disposable signed root or a guest with network disabled.
set -eu

virtiofsd_linkage=${1:-dynamic}
case "$virtiofsd_linkage" in
    dynamic|static) ;;
    *) echo "Expected dynamic or static virtiofsd linkage" >&2; exit 2 ;;
esac

scratch=$(mktemp -d /tmp/native-rust.XXXXXX)
trap 'rm -rf "$scratch"' EXIT
cd "$scratch"
export CARGO_HOME="$scratch/cargo-home" CARGO_NET_OFFLINE=true

rustc --version | tee rustc.version
cargo --version | tee cargo.version
grep -q '^rustc 1\.99\.1 ' rustc.version
grep -q '^cargo 1\.99\.1 ' cargo.version
test "$(rustc --print sysroot)" = /usr
cargo clippy --version
rustfmt --version
/usr/lib/rustlib/x86_64-unknown-linux-gnu/bin/rust-lld -flavor gnu --version

mkdir -p src helper/src cmake-project
cat > Cargo.toml <<'TOML'
[package]
name = "native-rust-probe"
version = "0.0.0"
edition = "2024"

[dependencies]
helper = { path = "helper" }
TOML

cat > helper/Cargo.toml <<'TOML'
[package]
name = "helper"
version = "0.0.0"
edition = "2024"
TOML

cat > helper/src/lib.rs <<'RS'
use std::ffi::{CStr, c_char};

#[link(name = "z")]
unsafe extern "C" {
    fn zlibVersion() -> *const c_char;
}

pub fn zlib_version() -> &'static CStr {
    unsafe { CStr::from_ptr(zlibVersion()) }
}
RS

cat > src/main.rs <<'RS'
fn main() {
    assert!(!helper::zlib_version().to_bytes().is_empty());
    println!("{:?}", helper::zlib_version());
}

#[test]
fn calls_zlib() {
    main();
}
RS

cargo generate-lockfile --offline
cargo build --offline --locked
cargo test --offline --locked
./target/debug/native-rust-probe

bindgen /usr/include/zlib.h --output bindings.rs
rustc --edition=2021 --crate-type lib --emit metadata --crate-name zlib_bindings bindings.rs

cat > src/lib.rs <<'RS'
#[repr(C)]
pub struct NativeProbe {
    pub value: u32,
}

#[unsafe(no_mangle)]
pub extern "C" fn probe() -> NativeProbe {
    NativeProbe { value: 1 }
}
RS
cbindgen --lang c --output probe.h .
grep -q 'struct NativeProbe' probe.h
printf '#include "probe.h"\n' | gcc -x c -fsyntax-only -
cargo cbuild --version

cat > cmake-project/CMakeLists.txt <<'CMAKE'
cmake_minimum_required(VERSION 3.19)
project(NativeRustProbe LANGUAGES C)
find_package(Corrosion CONFIG REQUIRED)
file(REAL_PATH "${Corrosion_DIR}" corrosion_dir)
if(NOT corrosion_dir STREQUAL "/usr/lib/cmake/Corrosion")
    message(FATAL_ERROR "Unexpected Corrosion_DIR: ${Corrosion_DIR}")
endif()
corrosion_import_crate(MANIFEST_PATH ../Cargo.toml)
CMAKE
cmake -G Ninja -S cmake-project -B cmake-build

/usr/libexec/virtiofsd --version
ssserver --version

for binary in /usr/libexec/virtiofsd /usr/bin/ssserver; do
    readelf --program-headers --wide "$binary" | grep -q 'GNU_RELRO'
    readelf --dynamic --wide "$binary" > dynamic
    grep -q '(FLAGS_1).*PIE' dynamic
    grep -Eq 'BIND_NOW|\(FLAGS_1\).*NOW' dynamic
    grep -q '(RELR)' dynamic
done

readelf --dynamic --wide /usr/libexec/virtiofsd > virtiofsd.dynamic
if [ "$virtiofsd_linkage" = dynamic ]; then
    name=$(sed -n 's/.*Shared library: \[\(libstd-[^]]*\.so\)\].*/\1/p' virtiofsd.dynamic)
    test -n "$name"
    test -f "/usr/lib/$name"
    printf 'virtiofsd links to %s\n' "$name"
elif grep -q 'Shared library: \[libstd-' virtiofsd.dynamic; then
    echo 'Static virtiofsd unexpectedly loads libstd' >&2
    exit 1
fi
