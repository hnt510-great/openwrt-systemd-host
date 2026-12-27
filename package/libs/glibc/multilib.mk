# SPDX-License-Identifier: GPL-2.0-only
# Separate DESTDIR. The signed Stage 3 i686 CRT is visible only in this build.
GLIBC32_RUN = $(NATIVE_PKG_RUN) --extra-ro-bind "$(NATIVE_WORK_DIR)/../../layers/m2-glibc32/upper:/work/gcc32"
GLIBC32_GCC_MAJOR:=$(firstword $(subst ., ,$(call qstrip,$(CONFIG_GCC_VERSION))))
GLIBC32_FLAGS:=-m32 -march=i686 -B/work/gcc32/usr/lib/gcc/$(REAL_GNU_TARGET_NAME)/$(GLIBC32_GCC_MAJOR)/32/ -L/work/gcc32/usr/lib32
# Only this bootstrap layer lives outside /usr. -B finds the CRT but not
# the target-specific C++ headers normally found by an installed g++ -m32.
GLIBC32_CXX_HEADERS:=/work/gcc32/usr/include/c++/$(GLIBC32_GCC_MAJOR)/$(REAL_GNU_TARGET_NAME)/32

define Glibc32/Configure
	$(GLIBC32_RUN) --script ' \
		without_march() { printf "%s\n" "$$$$1" | sed -E "s/(^|[[:space:]])-march=[^[:space:]]+//g"; }; \
		mkdir -p i686 && cd i686 && \
		CFLAGS="$$$$(without_march "$$$$CFLAGS")" CXXFLAGS="$$$$(without_march "$$$$CXXFLAGS")" \
		CXX="g++ $(GLIBC32_FLAGS) -isystem $(GLIBC32_CXX_HEADERS)" \
		CC="gcc $(GLIBC32_FLAGS)" BUILD_CC=gcc libc_cv_slibdir=/usr/lib32 libc_cv_rtlddir=/lib \
		use_ldconfig=no /work/src/configure --build=x86_64-openwrt-linux-gnu \
		--host=i686-openwrt-linux-gnu --prefix=/usr --libdir=/usr/lib32 --sysconfdir=/etc \
		--with-headers=/usr/include --enable-kernel=6.12.0 --enable-stack-protector=yes \
		--enable-bind-now --enable-fortify-source=1 --disable-profile --disable-werror --without-gd --without-cvs'
endef

define Glibc32/Compile
	$(GLIBC32_RUN) -- /usr/bin/make -C i686 -j$(NATIVE_JOBS)
endef

define Glibc32/Install
	$(GLIBC32_RUN) -- /usr/bin/make -C i686 DESTDIR=/work/destdir/i686 install
	sed -i -e 's,/usr/lib32/,,g' -e 's,/lib/,,g' $(PKG_INSTALL_DIR)/i686/usr/lib32/libc.so
	test -s $(PKG_INSTALL_DIR)/i686/usr/include/gnu/stubs-32.h
endef
