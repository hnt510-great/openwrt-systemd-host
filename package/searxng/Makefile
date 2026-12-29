# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

PKG_NAME:=searxng
PKG_VERSION:=2026.3.29
PKG_RELEASE:=1

PKG_SOURCE_VERSION:=7ac4ff39fee4cdde223dbab6a83af9c26b56366e
PKG_SOURCE:=$(PKG_NAME)-$(PKG_SOURCE_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/searxng/searxng/tar.gz/$(PKG_SOURCE_VERSION)?
PKG_HASH:=0a99d5cb8fbd8b141507d7fa8d098cfdc5b6ee676ea2ae2825a8280a9b957073
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-$(PKG_SOURCE_VERSION)

PKG_LICENSE:=AGPL-3.0-or-later
PKG_LICENSE_FILES:=LICENSE

# setup.py imports searx, including its configuration schema and YAML reader.
NATIVE_TOOL_DEPENDS:=python3 python3-build python3-installer python3-setuptools \
	python3-msgspec python3-yaml python3-searxng-typing-extensions

include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/feeds/packages/lang/python/python3-package.mk

SEARXNG_SITE:=/usr/lib/searxng/site-packages
SEARXNG_REV:=$(call version_abbrev,$(PKG_SOURCE_VERSION))
PYTHON3_PKG_BUILD_VARS:=PYTHONPATH=$(SEARXNG_SITE) SEARXNG_DISABLE_ETC_SETTINGS=1
PYTHON3_PKG_WHEEL_VERSION:=$(PKG_VERSION)+$(SEARXNG_REV)

# requirements.txt pins five versions different from the shared packages.
# AnyIO 4.14 also keeps that environment compatible with typing-extensions 4.15.
define Package/searxng
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=Web Servers/Proxies
  TITLE:=SearXNG metasearch engine
  URL:=https://searxng.org/
  USERID:=searxng:searxng
  DEPENDS:=+python3 +uwsgi +uwsgi-python3-plugin +nginx +valkey-server \
    +python3-searxng-certifi +python3-babel +python3-flask-babel +python3-flask \
    +python3-jinja2 +python3-searxng-lxml +python3-searxng-pygments +python3-searxng-dateutil \
    +python3-yaml +python3-httpx +python3-httpx-socks +python3-sniffio +python3-valkey \
    +python3-markdown-it-py +python3-msgspec +python3-typer +python3-isodate +python3-whitenoise \
    +python3-searxng-typing-extensions +python3-cloudscraper +python3-searxng-anyio
endef

define Package/searxng/description
  SearXNG aggregates search results from multiple services without tracking users.
endef

define Package/searxng/conffiles
/etc/searxng/settings.yml
/etc/searxng/uwsgi.ini
endef

# Export the metadata used by searx/version.py freeze for a source tree
# without .git. The sdist version is the UTC commit date and short revision.
define Build/Prepare
	$(call Build/Prepare/Default)
	printf '%s\n' \
		'VERSION_STRING = "$(PYTHON3_PKG_WHEEL_VERSION)"' \
		'VERSION_TAG = "$(PYTHON3_PKG_WHEEL_VERSION)"' \
		'DOCKER_TAG = "$(PKG_VERSION)-$(SEARXNG_REV)"' \
		'GIT_URL = "https://github.com/searxng/searxng"' \
		'GIT_BRANCH = "master"' > $(PKG_BUILD_DIR)/searx/version_frozen.py
endef

define Package/searxng/install
	$(INSTALL_DIR) $(1)$(SEARXNG_SITE)
	$(CP) $(PKG_INSTALL_DIR)$(PYTHON3_PKG_DIR)/. $(1)$(SEARXNG_SITE)/
	$(INSTALL_DIR) $(1)/etc/searxng $(1)/etc/init.d $(1)/usr/libexec
	$(INSTALL_CONF) $(PKG_BUILD_DIR)/utils/templates/etc/searxng/settings.yml $(1)/etc/searxng/
	$(INSTALL_DATA) ./files/searxng.uwsgi.ini $(1)/etc/searxng/uwsgi.ini
	$(INSTALL_DATA) ./files/initialize-settings.py $(1)/usr/libexec/searxng-initialize.py
	$(INSTALL_BIN) ./files/searxng.init $(1)/etc/init.d/searxng
endef

$(eval $(call BuildPackage,searxng))
