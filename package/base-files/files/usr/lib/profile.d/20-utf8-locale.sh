# Use a UTF-8 login locale when the corresponding glibc data is installed.
if [ -z "${LANG:-}" ] && [ -z "${LC_ALL:-}" ] &&
	[ -r /usr/lib/locale/C.utf8/LC_CTYPE ]; then
	export LANG=C.UTF-8
fi
