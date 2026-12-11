#!/bin/sh
# Per-user install; existing system packages are never modified.
set -eu
PULSE_AUTOSTART=false
case "${1:-}" in
    --autostart) PULSE_AUTOSTART=true ;;
    '') ;;
    *) printf 'Usage: %s [--autostart]\n' "$0" >&2; exit 2 ;;
esac
PULSE_SOURCE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PULSE_DATA=${XDG_DATA_HOME:-"$HOME/.local/share"}
PULSE_DEST="$PULSE_DATA/pulse-monitor"
/usr/bin/python3 -c 'import psutil, gi; gi.require_version("Gtk", "3.0")'
mkdir -p "$PULSE_DEST/typelib" "$PULSE_DATA/applications"
if ! /usr/bin/python3 -c 'import gi; gi.require_version("AyatanaAppIndicator3", "0.1")' 2>/dev/null; then
    /usr/bin/python3 -c 'import ctypes; ctypes.CDLL("libayatana-appindicator3.so.1")'
    PULSE_TMP=$(mktemp -d)
    trap 'rm -rf "$PULSE_TMP"' EXIT HUP INT TERM
    (cd "$PULSE_TMP" && apt-get download gir1.2-ayatanaappindicator3-0.1)
    for package in "$PULSE_TMP"/*.deb; do dpkg-deb -x "$package" "$PULSE_TMP/unpacked"; done
    find "$PULSE_TMP/unpacked" -name 'AyatanaAppIndicator3-0.1.typelib' -exec cp '{}' "$PULSE_DEST/typelib/" \;
fi
cp "$PULSE_SOURCE/pulse.py" "$PULSE_SOURCE/metrics.py" "$PULSE_SOURCE/process_table.py" "$PULSE_SOURCE/launch.sh" "$PULSE_DEST/"
cp "$PULSE_SOURCE/../assets/PulseWidget.png" "$PULSE_DEST/"
cp "$PULSE_SOURCE/../LICENSE" "$PULSE_DEST/"
chmod 755 "$PULSE_DEST/launch.sh"
# Escape special characters for Desktop Entry quoted Exec arguments.
/usr/bin/python3 - "$PULSE_DEST" "$PULSE_DATA/applications/pulse-monitor.desktop" <<'PYTHON'
import pathlib, sys
root = pathlib.Path(sys.argv[1])
launcher = str(root/'launch.sh')
for char in ('\\', '"', '`', '$'):
    launcher = launcher.replace(char, '\\'+char)
launcher = launcher.replace('%', '%%')
pathlib.Path(sys.argv[2]).write_text('[Desktop Entry]\nType=Application\nName=Pulse Monitor\nComment=CPU, GPU and memory usage\nExec="'+launcher+'"\nIcon='+str(root/'PulseWidget.png')+'\nTerminal=false\nCategories=System;Monitor;\nStartupNotify=false\n')
PYTHON
printf 'Installed: %s\n' "$PULSE_DEST"
# GNOME Shell caches extension modules until the shell process starts again.
# X11 can restart the shell in place, so install and update load the copied files immediately.
case "$(LC_ALL=C gnome-shell --version 2>/dev/null || true)" in
    'GNOME Shell 46.'*)
        PULSE_UUID=pulse-panel-colors@pulse-monitor
        PULSE_EXTENSION="$PULSE_DATA/gnome-shell/extensions/$PULSE_UUID"
        mkdir -p "$PULSE_EXTENSION"
        cp "$PULSE_SOURCE/gnome/$PULSE_UUID/extension.js" "$PULSE_SOURCE/gnome/$PULSE_UUID/metadata.json" "$PULSE_EXTENSION/"
        touch "$PULSE_DEST/.enable-panel-colors"
        PULSE_COLORS_READY=false
        PULSE_USER_DISABLED=false
        case "$(gsettings get org.gnome.shell disabled-extensions 2>/dev/null || true)" in
            *"'$PULSE_UUID'"*) PULSE_USER_DISABLED=true ;;
        esac
        pulse_shell_owner() {
            gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
                --method org.freedesktop.DBus.GetNameOwner org.gnome.Shell 2>/dev/null || true
        }
        pulse_shell_alive() {
            gdbus call --session --dest org.gnome.Shell --object-path /org/gnome/Shell \
                --method org.freedesktop.DBus.Peer.Ping >/dev/null 2>&1
        }
        pulse_enable_colors() {
            [ "$PULSE_USER_DISABLED" = false ] || return 1
            command -v gnome-extensions >/dev/null 2>&1 || return 1
            delay=0
            while [ "$delay" -lt 8 ]; do
                if gnome-extensions info "$PULSE_UUID" >/dev/null 2>&1 &&
                    gnome-extensions enable "$PULSE_UUID" >/dev/null 2>&1 &&
                    gnome-extensions list --enabled 2>/dev/null | grep -Fxq "$PULSE_UUID"; then
                    rm -f "$PULSE_DEST/.enable-panel-colors"
                    return 0
                fi
                delay=$((delay + 1))
                sleep 1
            done
            return 1
        }
        pulse_restart_shell() {
            [ "${XDG_SESSION_TYPE:-}" != wayland ] || return 1
            [ -z "${WAYLAND_DISPLAY:-}" ] || return 1
            [ -n "${DISPLAY:-}" ] || return 1
            command -v xdotool >/dev/null 2>&1 || return 1
            command -v gdbus >/dev/null 2>&1 || return 1
            pgrep -u "$(id -u)" -x gnome-shell >/dev/null 2>&1 || return 1
            pulse_shell_alive || return 1
            PULSE_DEV_TOOLS=$(gsettings get org.gnome.shell development-tools 2>/dev/null || printf 'false')
            if [ "$PULSE_DEV_TOOLS" != true ]; then
                gsettings set org.gnome.shell development-tools true >/dev/null 2>&1 || return 1
                sleep 0.3
            fi
            PULSE_OWNER_BEFORE=$(pulse_shell_owner)
            PULSE_CLIP_HOLD=$(mktemp -d)
            PULSE_CLIP_PID=
            command -v /usr/bin/python3 >/dev/null 2>&1 || return 1
            PULSE_CLIP_HOLD="$PULSE_CLIP_HOLD" /usr/bin/python3 - <<'PYTHON' >/dev/null 2>&1 &
import os
import gi
gi.require_version('Gdk', '3.0')
gi.require_version('Gtk', '3.0')
from gi.repository import Gdk, GLib, Gtk
hold = os.environ['PULSE_CLIP_HOLD']
clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
previous = clipboard.wait_for_text()
clipboard.set_text('restart', -1)
open(os.path.join(hold, 'ready'), 'w').close()
def tick():
    if os.path.exists(os.path.join(hold, 'done')):
        if previous is not None:
            clipboard.set_text(previous, -1)
            clipboard.store()
        Gtk.main_quit()
        return False
    clipboard.set_text('restart', -1)
    return True
GLib.timeout_add(150, tick)
GLib.timeout_add_seconds(20, Gtk.main_quit)
Gtk.main()
PYTHON
            PULSE_CLIP_PID=$!
            ready_wait=0
            while [ ! -f "$PULSE_CLIP_HOLD/ready" ] && [ "$ready_wait" -lt 20 ]; do
                ready_wait=$((ready_wait + 1))
                sleep 0.1
            done
            [ -f "$PULSE_CLIP_HOLD/ready" ] || return 1
            # Paste the ASCII command so an active Hangul input method cannot rewrite it.
            xdotool key --clearmodifiers alt+F2 >/dev/null 2>&1 || true
            sleep 0.55
            xdotool key --clearmodifiers ctrl+a >/dev/null 2>&1 || true
            xdotool key --clearmodifiers ctrl+v >/dev/null 2>&1 || true
            sleep 0.2
            xdotool key --clearmodifiers Return >/dev/null 2>&1 || true
            PULSE_RESTARTED=false
            waited=0
            while [ "$waited" -lt 20 ]; do
                PULSE_OWNER_NOW=$(pulse_shell_owner)
                if [ -n "$PULSE_OWNER_NOW" ] && [ "$PULSE_OWNER_NOW" != "$PULSE_OWNER_BEFORE" ] && pulse_shell_alive; then
                    PULSE_RESTARTED=true
                    break
                fi
                waited=$((waited + 1))
                sleep 0.5
            done
            if [ -n "$PULSE_CLIP_PID" ]; then
                touch "$PULSE_CLIP_HOLD/done"
                wait "$PULSE_CLIP_PID" 2>/dev/null || true
            fi
            rm -rf "$PULSE_CLIP_HOLD"
            if [ "$PULSE_DEV_TOOLS" != true ]; then
                gsettings set org.gnome.shell development-tools "$PULSE_DEV_TOOLS" >/dev/null 2>&1 || true
            fi
            if [ "$PULSE_RESTARTED" = true ]; then
                sleep 1
                return 0
            fi
            xdotool key --clearmodifiers Escape >/dev/null 2>&1 || true
            return 1
        }
        if [ "$PULSE_USER_DISABLED" = false ] && pulse_restart_shell && pulse_enable_colors; then
            PULSE_COLORS_READY=true
        elif [ "$PULSE_USER_DISABLED" = false ]; then
            pulse_enable_colors || true
        fi
        if [ "$PULSE_COLORS_READY" = true ]; then
            printf '상단 바 글자색을 적용했습니다.\n'
        elif [ "$PULSE_USER_DISABLED" = true ]; then
            rm -f "$PULSE_DEST/.enable-panel-colors"
            printf '상단 바 글자색 확장이 꺼져 있습니다. 쓰려면 gnome-extensions enable %s 를 실행하세요.\n' "$PULSE_UUID"
        else
            printf '상단 바 글자색을 적용하려면 다시 로그인한 뒤 Pulse를 실행하세요.\n'
        fi
        ;;
esac
if [ "$PULSE_AUTOSTART" = true ]; then
    PULSE_CONFIG=${XDG_CONFIG_HOME:-"$HOME/.config"}
    mkdir -p "$PULSE_CONFIG/autostart"
    /usr/bin/python3 - "$PULSE_DATA/applications/pulse-monitor.desktop" "$PULSE_CONFIG/autostart/pulse-monitor.desktop" <<'PYTHON'
import pathlib, sys
text = pathlib.Path(sys.argv[1]).read_text()
text = '\n'.join(line+' --background' if line.startswith('Exec=') else line for line in text.splitlines())
pathlib.Path(sys.argv[2]).write_text(text+'\nX-GNOME-Autostart-enabled=true\n')
PYTHON
    printf 'Login autostart enabled.\n'
fi
