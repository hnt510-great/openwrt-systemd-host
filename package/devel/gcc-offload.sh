#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
set -eu
action=$1
target=$2
jobs=$3
host=x86_64-openwrt-linux-gnu
tools=/work/build/tools/usr
dest=/work/destdir
version=$(gcc -dumpversion)
major=${version%%.*}
accel=usr/lib/gcc/$host/$major/accel/$target
export PATH="$tools/bin:$PATH"
# Device libraries use their own target flags. Keep source paths portable.
export CFLAGS_FOR_TARGET="-O2 -ffile-prefix-map=/work=/usr/src/gcc-$target"
export CXXFLAGS_FOR_TARGET="$CFLAGS_FOR_TARGET" FCFLAGS_FOR_TARGET="$CFLAGS_FOR_TARGET"

case "$target" in
	nvptx-none) options=--enable-newlib-io-long-long ;;
	amdgcn-amdhsa) options=--disable-libquadmath ;;
	*) exit 2 ;;
esac
case "$action" in
	configure)
		# libcpp passes translated diagnostics through const char *.
		# Keep the warning for the device compiler without making it fatal.
		export CXXFLAGS="$CXXFLAGS -Wno-error=format-security"
		mkdir -p "$tools/bin" "$tools/$target/bin"
		if [ "$target" = nvptx-none ]; then
			mkdir nvptx
			(cd nvptx && /work/src/nvptx_tools/configure --prefix=/usr &&
				make -j"$jobs" && make install prefix="$tools")
		else
			for pair in ar:llvm-ar ranlib:llvm-ranlib as:llvm-mc nm:llvm-nm ld:lld; do
				cmd=${pair%:*}
				test -x "/usr/bin/${pair#*:}"
				ln -s "/usr/bin/${pair#*:}" "$tools/bin/$target-$cmd"
				ln -s "../../bin/$target-$cmd" "$tools/$target/bin/$cmd"
			done
			llvm-mc --version | grep -q amdgcn
		fi
		../src/configure --prefix=/usr --libexecdir=/usr/lib --libdir=/usr/lib \
			--build="$host" --host="$host" --target="$target" --enable-as-accelerator-for="$host" \
			--disable-bootstrap --disable-sjlj-exceptions --enable-languages=c,c++,fortran,lto \
			--enable-checking=release --disable-nls \
			--with-gcc-major-version-only --without-isl --with-system-zlib --with-zstd "$options"
		;;
	compile) make -j"$jobs" ;;
	install)
		make DESTDIR="$dest" install
		cd "$dest"
		test -x "$accel/mkoffload"
		mkdir -p usr/bin
		cp -a "$tools/bin/." usr/bin/
		cp -a "$tools/$target" usr/
		for dir in "usr/$target/lib" "usr/lib/gcc/$target/$major"; do
			test -d "$dir" || continue
			(cd "$dir" && find . -type f \( -name '*.a' -o -name '*.spec' \) -exec cp --parents '{}' "$dest/$accel/" \;)
		done
		find "$accel" -name libgomp.a | grep -q .
		driver="$host-accel-$target"
		find usr/bin -mindepth 1 ! -name "$target-*" ! -name "$driver-gcc" ! -name "$driver-lto-dump" -delete
		test -x "usr/bin/$driver-gcc"
		test -x "usr/bin/$driver-lto-dump"
		rm -rf usr/share usr/include "usr/lib/gcc/$target" "usr/$target/lib" "usr/$target/include"
		rm -rf "$accel/plugin" "$accel/install-tools" "$accel/include-fixed"
		find usr/lib -maxdepth 1 -type f -delete
		find usr/lib -maxdepth 1 -type l -delete
		find usr -name '*.la' -delete
		;;
	*) exit 2 ;;
esac
