include $(TOPDIR)/rules.mk

PKG_NAME:=cmake
PKG_VERSION:=4.4.3
PKG_VERSION_MAJOR:=$(word 1,$(subst ., ,$(PKG_VERSION))).$(word 2,$(subst ., ,$(PKG_VERSION)))
PKG_RELEASE:=1

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://github.com/Kitware/CMake/releases/download/v$(PKG_VERSION)/ \
	https://cmake.org/files/v$(PKG_VERSION_MAJOR)/
PKG_HASH:=c46400618b4f1f2b43507f24fb22f3ae830c3416cf23b776e16e1d413aa892f0

PKG_LICENSE:=BSD-3-Clause
PKG_LICENSE_FILES:=LICENSE.rst
PKG_CPE_ID:=cpe:/a:kitware:cmake

PKG_BUILD_DEPENDS:=ninja
PKG_BUILD_PARALLEL:=1

include $(INCLUDE_DIR)/package.mk

define Package/cmake
  SECTION:=devel
  CATEGORY:=Development
  TITLE:=Cross-platform build system generator
  URL:=https://cmake.org/
  DEPENDS:=+zlib +libzstd +liblzma +libexpat +libbz2 +libopenssl +libstdcpp
endef

define Package/cmake/description
  CMake is an extensible, open-source system that manages the build process in
  an operating system and in a compiler-independent manner.
endef

NATIVE_DEV_DEPENDS:=zlib-dev libzstd-dev liblzma-dev libexpat-dev libbz2-dev libopenssl-dev
NATIVE_TOOL_DEPENDS:=ninja
NATIVE_PKG_JOBS?=4

define Build/Configure
	$(NATIVE_PKG_RUN) -- /work/src/bootstrap \
		--prefix=/usr \
		--parallel=$(NATIVE_PKG_JOBS) \
		--no-debugger \
		--system-zlib \
		--system-zstd \
		--system-liblzma \
		--system-expat \
		--system-bzip2 \
		--generator=Ninja \
		-- \
		-DCMAKE_USE_OPENSSL=ON \
		-DBUILD_TESTING=OFF \
		-DBUILD_CursesDialog=OFF
endef

define Build/Compile
	+$(NATIVE_PKG_RUN) $(if $(MAKE_JOBSERVER),--jobserver-auth="$(MAKE_JOBSERVER)") -- \
		/usr/bin/ninja $(NATIVE_NINJA_JOB_ARG) $(if $(findstring s,$(OPENWRT_VERBOSE)),-v)
endef

define Build/Install
	+$(NATIVE_PKG_RUN) $(if $(MAKE_JOBSERVER),--jobserver-auth="$(MAKE_JOBSERVER)") --env DESTDIR=/work/destdir -- \
		/usr/bin/ninja $(NATIVE_NINJA_JOB_ARG) install
endef

define Package/cmake/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/usr/share/cmake-$(PKG_VERSION_MAJOR)
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/cmake $(1)/usr/bin/
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/cpack $(1)/usr/bin/
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/ctest $(1)/usr/bin/
	$(CP) $(PKG_INSTALL_DIR)/usr/share/cmake-$(PKG_VERSION_MAJOR)/* $(1)/usr/share/cmake-$(PKG_VERSION_MAJOR)/
endef

$(eval $(call BuildPackage,cmake))
