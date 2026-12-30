include $(TOPDIR)/rules.mk

PKG_NAME:=spice-gtk
PKG_VERSION:=0.43
PKG_RELEASE:=1
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz
PKG_SOURCE_URL:=https://www.spice-space.org/download/gtk
PKG_HASH:=cee26e5b2d22909f35b40a94398d1e863ca3962ee46494ca97aab206abc3203b
PKG_LICENSE:=LGPL-2.1-or-later
PKG_LICENSE_FILES:=COPYING
PKG_INSTALL:=1
PKG_BUILD_PARALLEL:=1
NATIVE_DEV_DEPENDS:=libgtk3-dev libepoxy-dev libwayland-dev wayland-protocols-dev pixman-dev \
	libopenssl-dev libjpeg-turbo-dev zlib-dev json-glib-dev systemd-dev gstreamer1-dev gst1-plugins-base-dev spice-protocol
NATIVE_TOOL_DEPENDS:=python3 python3-pyparsing python3-six glib2-utils wayland-scanner

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/meson.mk
include $(INCLUDE_DIR)/gobject-introspection.mk

MESON_ARGS += \
	-Dauto_features=disabled -Dgtk=enabled -Degl=enabled -Dwayland-protocols=enabled \
	-Dintrospection=enabled -Dvapi=disabled -Dgtk_doc=disabled \
	-Dwebdav=disabled -Dusbredir=disabled -Dlibcap-ng=disabled \
	-Dpolkit=disabled -Dsmartcard=disabled -Dsasl=disabled \
	-Dopus=disabled -Dlz4=disabled -Dcoroutine=ucontext \
	-Dspice-common:generate-code=client -Dspice-common:python-checks=true \
	-Dspice-common:smartcard=disabled -Dspice-common:opus=disabled \
	-Dspice-common:manual=false -Dspice-common:tests=false

define Package/spice-gtk
  SECTION:=libs
  CATEGORY:=Libraries
  TITLE:=SPICE GTK3 Wayland console with OpenGL and Python metadata
  URL:=https://www.spice-space.org/
  DEPENDS:=@TARGET_x86_64 @USE_GLIBC +libgtk3 +libepoxy +libwayland +wayland-protocols +pixman +libopenssl +libjpeg +zlib +json-glib +libudev-systemd +libgst1app +libgst1audio +libgst1video +libgstreamer1 \
	+gstreamer1-plugins-good +gst1-mod-app +gst1-mod-audioconvert +gst1-mod-audioresample +gst1-mod-autodetect +gst1-mod-pulse
endef

define Package/spice-gtk/install
	$(INSTALL_DIR) $(1)/usr/lib/girepository-1.0
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/libspice-client*.so.* $(1)/usr/lib/
	$(CP) $(PKG_INSTALL_DIR)/usr/lib/girepository-1.0/SpiceClient*.typelib $(1)/usr/lib/girepository-1.0/
endef

$(eval $(call BuildPackage,spice-gtk))
