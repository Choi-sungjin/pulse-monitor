#!/bin/sh
set -eu
PULSE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export GI_TYPELIB_PATH="$PULSE_DIR/typelib${GI_TYPELIB_PATH:+:$GI_TYPELIB_PATH}"
# A newly copied extension becomes discoverable when the user's shell starts.
PULSE_PENDING="$PULSE_DIR/.enable-panel-colors"
if [ -f "$PULSE_PENDING" ] && [ "${1:-}" != '--diagnostics' ]; then
    (
        PULSE_UUID=pulse-panel-colors@pulse-monitor
        for delay in 1 2 4; do
            if gnome-extensions info "$PULSE_UUID" >/dev/null 2>&1; then
                disabled=$(gsettings get org.gnome.shell disabled-extensions) || exit 0
                case "$disabled" in
                    *"'$PULSE_UUID'"*) rm -f "$PULSE_PENDING"; exit 0 ;;
                esac
                if gnome-extensions enable "$PULSE_UUID" &&
                    gnome-extensions list --enabled | grep -Fxq "$PULSE_UUID"; then
                    rm -f "$PULSE_PENDING"
                    exit 0
                fi
            fi
            sleep "$delay"
        done
    ) </dev/null >/dev/null 2>&1 &
fi
exec /usr/bin/python3 "$PULSE_DIR/pulse.py" "$@"
