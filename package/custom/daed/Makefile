include $(TOPDIR)/rules.mk

PKG_NAME:=daed
PKG_VERSION:=2.1.3
PKG_RELEASE:=1

# The archived upstream dae-wing (b089b56 + local router fixes) and daed v2.1.1
# dashboard (prebuilt webrender/web/ plus web-src/ workspace) are maintained in
# the package/custom/daed/src Git submodule. See docs/daed.md.
#
# Primary download source: upstream dae core release (including the BPF headers
# submodule), tracked automatically by scripts/update-custom-packages.py.
# patches/ carries six local changes on top: a Vision UDP fix in the outbound
# library (001), the splice handover for Vision flows after their direct switch
# (002 in the outbound library, 003 in dae core), and opt-in router-audit
# DNS/connection events (004-005) and pinned Go module requirements (006).
PKG_SOURCE:=dae-$(PKG_VERSION)-full-src.tar.xz
PKG_SOURCE_URL:=https://github.com/daeuniverse/dae/releases/download/v$(PKG_VERSION)/
PKG_SOURCE_URL_FILE:=dae-full-src.tar.xz
PKG_HASH:=36c5ec1c05c229cf5735d1368eec4940890f830e5b757b046140c7bc9abd077c

# The outbound proxy library that dae-wing and dae core pin through
# "replace github.com/daeuniverse/outbound => github.com/olicesx/outbound".
# The module zip from the Go proxy (the one go.sum verifies) is unpacked to
# third_party/outbound so patches/ can fix it; patch 001 points both go.mod
# replace directives there. Keep the version equal to those directives.
DAED_OUTBOUND_VERSION:=v0.0.0-sticky-ip.0.20260918090140-cc86ced2e683
DAED_OUTBOUND_HASH:=c7ab45a9d8d6a5ab8a1f2b8d38c9d6196ad34b2578d212af52d3661b7813204d

PKG_MAINTAINER:=daeuniverse <https://github.com/daeuniverse/daed>
PKG_LICENSE:=AGPL-3.0-only
PKG_LICENSE_FILES:=LICENSE dae-core/LICENSE

DAED_OUTBOUND_FILE:=olicesx-outbound-$(DAED_OUTBOUND_VERSION).zip
DAED_MODULE_PATCHES:=$(CURDIR)/patches/001-outbound-vision-udp-read-with-64k-buffer.patch \
	$(CURDIR)/patches/006-align-go-module-requirements.patch
GO_MODULE_DIRS:=dae-core .
GO_MODULE_EXTRA_DEPS:=$(DL_DIR)/$(DAED_OUTBOUND_FILE) $(CURDIR)/src/go.mod $(CURDIR)/src/go.sum $(DAED_MODULE_PATCHES)

NATIVE_TOOL_DEPENDS:=clang llvm-tools
PKG_BUILD_PARALLEL:=1

include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/feeds/packages/lang/golang/golang-package.mk

ifeq ($(NATIVE_BUILD),1)
NATIVE_TOOL_DEPENDS += golang$(NATIVE_GO_VERSION)
endif

DAED_OUTBOUND_DIR:=$(PKG_BUILD_DIR)/third_party/outbound
DAED_CORE_DIR:=$(PKG_BUILD_DIR)/dae-core
DAED_MAX_MATCH_SET_LEN:=1024

define Download/dae-outbound
  URL:=https://proxy.golang.org/github.com/olicesx/outbound/@v/
  URL_FILE:=$(DAED_OUTBOUND_VERSION).zip
  FILE:=$(DAED_OUTBOUND_FILE)
  HASH:=$(DAED_OUTBOUND_HASH)
endef

define Package/daed/Default
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=Web Servers/Proxies
  URL:=https://github.com/daeuniverse/daed
endef

define Package/daed
  $(call Package/daed/Default)
  TITLE:=dae eBPF transparent proxy with a web dashboard
  DEPENDS:=$(GO_ARCH_DEPENDS) @HAS_BPF_TOOLCHAIN \
	@KERNEL_DEBUG_INFO_BTF @KERNEL_BPF_STREAM_PARSER \
	+ca-bundle +kmod-sched-core +kmod-sched-bpf +kmod-veth
endef

define Package/daed/description
  daed bundles the dae transparent proxy, its GraphQL backend (dae-wing)
  and the web dashboard into one binary. dae splits traffic in the kernel
  with eBPF on tc hooks, so direct traffic never passes through a proxy
  process. It is an opt-in alternative to Passwall and refuses to start
  while Passwall is enabled. See docs/daed.md.
endef

define Package/daed/conffiles
/etc/config/daed
/etc/daed/wing.db
endef

define Package/daed-geoip
  $(call Package/daed/Default)
  TITLE:=GeoIP data for daed (from v2ray-geoip)
  DEPENDS:=+daed +v2ray-geoip
  PKGARCH:=all
endef

define Package/daed-geosite
  $(call Package/daed/Default)
  TITLE:=GeoSite data for daed (from v2ray-geosite)
  DEPENDS:=+daed +v2ray-geosite
  PKGARCH:=all
endef

DAED_BPF_ENV = \
	--env BPF_CLANG=/usr/bin/clang \
	--env BPF_STRIP_FLAG=-strip=/usr/bin/llvm-strip \
	--env "BPF_CFLAGS=-O2 -Wall -Werror -DMAX_MATCH_SET_LEN=$(DAED_MAX_MATCH_SET_LEN)" \
	--env BPF_TARGET=bpfel,bpfeb \
	--env BPF_TRACE_TARGET=$(GO_ARCH)

DAED_LDFLAGS:= \
	-s -w -buildid= \
	-X github.com/daeuniverse/dae-wing/db.AppName=$(PKG_NAME) \
	-X github.com/daeuniverse/dae-wing/db.AppVersion=$(PKG_VERSION) \
	-X github.com/daeuniverse/dae/common/consts.MaxMatchSetLen_=$(DAED_MAX_MATCH_SET_LEN)

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	$(HOST_TAR) -C $(CURDIR)/src --exclude=.git --exclude=web-src -cf - . | \
		$(HOST_TAR) -C $(PKG_BUILD_DIR) -xf -
	rm -rf $(DAED_CORE_DIR)
	mkdir -p $(DAED_CORE_DIR)
	$(HOST_TAR) -C $(DAED_CORE_DIR) -xJf $(DL_DIR)/$(PKG_SOURCE)
	# Same compression step as dae-wing's "make bundle": keep whichever of the
	# plain and gzip-compressed file is smaller.
	find $(PKG_BUILD_DIR)/webrender/web -type f -size +4k \
		! -name '*.gz' ! -name '*.woff' ! -name '*.woff2' | \
	while read -r file; do \
		gzip -9 -n -k "$$$$file"; \
		if [ "$$$$(stat -c %s "$$$$file")" -lt "$$$$(stat -c %s "$$$$file.gz")" ]; then \
			rm -f "$$$$file.gz"; \
		else \
			rm -f "$$$$file"; \
		fi; \
	done
	rm -rf $(PKG_BUILD_DIR)/third_party
	mkdir -p $(PKG_BUILD_DIR)/third_party/.unpack
	unzip -q -d $(PKG_BUILD_DIR)/third_party/.unpack $(DL_DIR)/$(DAED_OUTBOUND_FILE)
	mv $(PKG_BUILD_DIR)/third_party/.unpack/github.com/olicesx/outbound@$(DAED_OUTBOUND_VERSION) \
		$(DAED_OUTBOUND_DIR)
	rm -rf $(PKG_BUILD_DIR)/third_party/.unpack
	chmod -R u+w $(DAED_OUTBOUND_DIR)
	$(Build/Patch)
endef

# The two go.mod files must resolve the same local replacements as Build/Prepare.
define GoPackage/Prepare/Manifests
	mkdir -p "$(1)/dae-core" "$(1)/third_party/outbound"; \
	cp "$(CURDIR)/src/go.mod" "$(CURDIR)/src/go.sum" "$(1)/"; \
	$(HOST_TAR) -C "$(1)/dae-core" -xJf "$(DL_DIR)/$(PKG_SOURCE)" ./go.mod ./go.sum; \
	unzip -j -q -d "$(1)/third_party/outbound" "$(DL_DIR)/$(DAED_OUTBOUND_FILE)" \
		"github.com/olicesx/outbound@$(DAED_OUTBOUND_VERSION)/go.mod" \
		"github.com/olicesx/outbound@$(DAED_OUTBOUND_VERSION)/go.sum"; \
	(cd "$(1)" && GIT_CEILING_DIRECTORIES="$$tmp" git apply \
		--include=go.mod --include=dae-core/go.mod $(DAED_MODULE_PATCHES));
endef

define Build/Configure
endef

define Build/Compile
	$(NATIVE_GO_RUN) $(DAED_BPF_ENV) --env CGO_ENABLED=0 --env GOFLAGS=-mod=readonly --chdir /work/src/dae-core \
		-- "$(NATIVE_GO)" generate ./control/control.go
	$(NATIVE_GO_RUN) $(DAED_BPF_ENV) --env CGO_ENABLED=0 --env GOFLAGS=-mod=readonly --chdir /work/src/dae-core \
		-- "$(NATIVE_GO)" generate ./trace/trace.go
	$(NATIVE_GO_RUN) --env CGO_ENABLED=0 --env GOFLAGS=-mod=readonly -- "$(NATIVE_GO)" generate ./...
	$(NATIVE_GO_RUN) --env CGO_ENABLED=0 --env GOFLAGS=-mod=readonly -- "$(NATIVE_GO)" build \
		-mod=readonly -trimpath -buildvcs=false -tags embedallowed,trace \
		-ldflags "$(DAED_LDFLAGS)" -o /work/src/daed .
endef

define Package/daed/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/daed $(1)/usr/bin/daed
	$(INSTALL_DIR) $(1)/etc/config $(1)/etc/init.d
	$(INSTALL_CONF) ./files/daed.config $(1)/etc/config/daed
	$(INSTALL_BIN) ./files/daed.init $(1)/etc/init.d/daed
endef

# dae core searches $XDG_DATA_DIRS/dae, which defaults to /usr/share/dae.
define Package/daed-geoip/install
	$(INSTALL_DIR) $(1)/usr/share/dae
	$(LN) ../v2ray/geoip.dat $(1)/usr/share/dae/geoip.dat
endef

define Package/daed-geosite/install
	$(INSTALL_DIR) $(1)/usr/share/dae
	$(LN) ../v2ray/geosite.dat $(1)/usr/share/dae/geosite.dat
endef

$(eval $(call Download,dae-outbound))
$(eval $(call BuildPackage,daed))
$(eval $(call BuildPackage,daed-geoip))
$(eval $(call BuildPackage,daed-geosite))
