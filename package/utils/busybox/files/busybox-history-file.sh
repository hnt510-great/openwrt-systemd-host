# Apply the RAM-backed history defaults only to interactive BusyBox shells.
case "$-" in
	*i*) ;;
	*) return 0 ;;
esac
[ "/proc/$$/exe" -ef /bin/busybox ] || return 0

unset HISTFILE HISTFILESIZE HISTSIZE
HISTFILE=/tmp/.busybox_ash_history
# 256 is historical value; maximum is 2000 (256 on small builds).
HISTFILESIZE=256
HISTSIZE=256
# Ash can retain the export flag of an inherited HISTFILE across unset.
export -n HISTFILE HISTFILESIZE HISTSIZE 2>/dev/null || return 0
