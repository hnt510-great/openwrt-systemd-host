include $(TOPDIR)/rules.mk

PKG_NAME:=mutter
PKG_VERSION:=51.2
PKG_RELEASE:=1
PKG_SOURCE:=mutter-51.2.tar.xz
PKG_SOURCE_URL:=https://download.gnome.org/sources/mutter/51/
PKG_HASH:=6dbdcb65e7ee8b7821ca97875347d804ba9207720169eba307a321f025181b3d
PKG_LICENSE:=LGPL-2.1-or-later
NATIVE_DEV_DEPENDS:=libgraphene-dev pixman-dev gsettings-desktop-schemas-dev \
	libxkbcommon-dev xkeyboard-config-dev at-spi2-core-dev colord-dev liblcms2-dev libei-dev \
	libdisplay-info-dev libdrm-dev libpango-dev harfbuzz-dev fribidi-dev \
	libX11-dev libXcomposite-dev libXcursor-dev libXdamage-dev libXext-dev \
	libXfixes-dev libXi-dev libXrandr-dev libxcb-dev libXinerama-dev libXau-dev \
	gnome-desktop-dev libcanberra-dev libmesa-dev libglvnd-dev libwayland-dev \
	wayland-protocols-dev libxcvt-dev systemd-dev libgudev-dev libinput-dev \
	libwacom-dev libstartup-notification-dev libpipewire-dev libgtk3-dev xwayland-dev
NATIVE_TOOL_DEPENDS:=libxcvt-tools wayland-scanner glib2-utils gettext-tools python3-docutils
GNOME_DEV_DEPENDS:=+at-spi2-core-dev +colord-dev +libgraphene-dev +pixman-dev \
	+libxkbcommon-dev +liblcms2-dev +libwayland-dev +gsettings-desktop-schemas-dev \
	+libglvnd-dev +libX11-dev +libXfixes-dev +libXi-dev +libpango-dev \
	+fribidi-dev +harfbuzz-dev +libcairo-dev +libdrm-dev +libmesa-dev \
	+libei-dev +libdisplay-info-dev +gnome-desktop-dev +libcanberra-dev \
	+libgudev-dev +libstartup-notification-dev +libwacom-dev +libpipewire-dev \
	+gobject-introspection-dev +libXrandr-dev +libXinerama-dev +libXext-dev \
	+libXcomposite-dev +libXcursor-dev +libXdamage-dev +libxcb-dev +libXau-dev \
	+systemd-dev +libinput-dev
GNOME_PRIVATE_GIR_DIR:=lib/mutter-51
GNOME_TITLE:=GNOME Wayland compositor
GNOME_DEPENDS:=+glib2-gir +libgraphene +pixman +gsettings-desktop-schemas +libxkbcommon +at-spi2-core +colord +liblcms2 +libei +libdisplay-info +libdrm +libpango +harfbuzz +fribidi +libX11 +libXcomposite +libXcursor +libXdamage +libXext +libXfixes +libXi +xkeyboard-config +libXrandr +libxcb +libXinerama +libXau +gnome-desktop +libcanberra +libmesa +libwayland +libsystemd +libudev-systemd +libgudev +libinput +libwacom +libstartup-notification +libpipewire +libgtk3 +xwayland
GNOME_MESON_ARGS:=-Dremote_desktop=true -Dxwayland=true -Dxwayland_path=/usr/bin/Xwayland -Dintrospection=true -Dprofiler=false -Dtests=disabled -Dcogl_tests=false -Dclutter_tests=false -Dmutter_tests=false -Dinstalled_tests=false -Ddocs=false -Ddevkit=disabled -Dbash_completion=false

include $(INCLUDE_DIR)/gnome-package.mk

$(eval $(call BuildPackage,$(PKG_NAME)))

$(eval $(call BuildPackage,$(PKG_NAME)-dev))
