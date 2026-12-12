#!/bin/sh
# Run as a desktop user, optionally with absolute paths to signed gio and xdg-utils APKs.
set -eu

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
if [ "$#" -gt 0 ]; then
	apk extract --no-chown "$@"
	export PATH="$work/usr/bin:$PATH"
fi

unset BROWSER
export HOME="$work" XDG_CONFIG_HOME="$work/config" XDG_DATA_HOME="$work/data"
export XDG_CURRENT_DESKTOP=GNOME XDG_DATA_DIRS="$work/data" XDG_CONFIG_DIRS="$work/config"
mkdir -p config data/applications
cat >data/applications/check.desktop <<END
[Desktop Entry]
Type=Application
Name=URL test
Exec=$work/capture %u
MimeType=x-scheme-handler/https;
END
cat >capture <<'END'
#!/bin/sh
printf '%s\n' "$1" > "$HOME/captured"
END
chmod +x capture
printf '[Default Applications]\nx-scheme-handler/https=check.desktop;\n' >config/mimeapps.list

gio version
xdg-open --help | grep -F 'xdg-open {file | URL}'
gio mime x-scheme-handler/https | head -1 | grep -F check.desktop
url='https://example.invalid/test?a=1&b=2'
xdg-open "$url"
for i in 1 2 3 4 5; do
	[ -s captured ] && break
	sleep 1
done
test "$(cat captured)" = "$url"
echo 'HTTPS handler OK'
