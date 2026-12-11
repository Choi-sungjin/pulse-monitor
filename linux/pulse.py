#!/usr/bin/python3
"""Pulse Linux: native GTK window and Ubuntu panel indicator."""
import argparse
from html import escape
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time

from metrics import Collector, percent, vram_panel

ROOT = Path(__file__).resolve().parent
APP_ID = 'io.github.choi_sungjin.PulseMonitor'
PING_TARGET = '1.1.1.1'
PING_INTERVAL = 5
PANEL_SYSTEM = 'C {cpu}  G {gpu}  V {vram}  R {ram}'
SYSTEM_PLACEHOLDER = PANEL_SYSTEM.format(cpu='--', gpu='--', vram='--', ram='--')
PANEL_WIDTH_HINT = PANEL_SYSTEM.format(cpu=100, gpu=100, vram='192.0/192.0', ram=100) + '  P 1000ms  S ↓1000.0 Mbps ↑1000.0 Mbps'
SPEED_SERVER_ID = '91'
SPEED_SERVER_LABEL = 'LibreSpeed · 로스앤젤레스'
SPEED_TIMEOUT = 35
USAGE_COLORS = (('#005A94', '#16713D', '#9B4100'), ('#82CFFF', '#8BEF9A', '#FFB766'))


def fmt(value, suffix='', digits=1):
    return '--' if value is None else f'{value:.{digits}f}{suffix}'


def colored_usage(text, color):
    return f'<span foreground="{color}">{escape(text)}</span>'


def parse_speed_result(report):
    results = json.loads(report)
    if not isinstance(results, list) or len(results) != 1 or not isinstance(results[0], dict):
        raise ValueError('Invalid LibreSpeed report')
    down, up = (results[0].get(direction) for direction in ('download', 'upload'))
    if not all(type(rate) in (int, float) and 0 < rate < math.inf for rate in (down, up)):
        raise ValueError('Missing LibreSpeed measurement')
    return down, up


def format_speed(mbps):
    if mbps < 0.001:
        bps = mbps * 1_000_000
        return f'{bps:.0f} bps' if bps >= 1 else f'{bps:.2g} bps'
    if mbps < 1:
        return f'{mbps * 1000:.0f} Kbps'
    return f'{mbps:.1f} Mbps'


def measure_ping():
    try:
        result = subprocess.run(
            ['ping', '-4', '-n', '-c', '1', '-W', '1', PING_TARGET],
            capture_output=True, text=True, timeout=2,
            env={**os.environ, 'LC_ALL': 'C'},
        )
    except subprocess.TimeoutExpired:
        return None, '응답 없음'
    except OSError:
        return None, '측정 실패'
    if result.returncode == 1:
        return None, '응답 없음'
    if result.returncode == 0:
        match = re.search(r'\btime=(\d+(?:\.\d+)?) ms', result.stdout)
        if match:
            return float(match[1]), None
    return None, '측정 실패'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--background', action='store_true')
    parser.add_argument('--diagnostics', action='store_true')
    options = parser.parse_args()
    if options.diagnostics:
        collector = Collector()
        collector.sample()
        time.sleep(0.3)
        snapshot = collector.sample()
        latency, error = measure_ping()
        snapshot['ping'] = {'target': PING_TARGET, 'latency_ms': latency, 'error': error}
        print(json.dumps(snapshot, ensure_ascii=False, indent=2))
        return

    import gi
    gi.require_version('Gtk', '3.0')
    gi.require_version('AyatanaAppIndicator3', '0.1')
    from gi.repository import Gtk, GLib, Gio, Gdk, AyatanaAppIndicator3 as Indicator
    from process_table import ProcessTable

    class Pulse(Gtk.Application):
        def __init__(self):
            super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
            self.started = False
            self.stop = threading.Event()
            self.last_update = 0
            self.snapshot = None
            self.panel_system = SYSTEM_PLACEHOLDER
            self.panel_ping = '--'
            self.panel_speed = '--'
            self.speed_process = None
            self.speed_timer = 0
            self.last_speed = None

        def do_activate(self):
            if self.started:
                self.window.show_all()
                self.window.present()
                return
            self.started = True
            self.hold()
            self.window = Gtk.ApplicationWindow(application=self, title='Pulse Monitor')
            self.window.set_default_size(960, 650)
            self.window.set_border_width(20)
            self.window.set_icon_from_file(str(ROOT / 'PulseWidget.png'))
            self.window.connect('delete-event', self.hide_window)
            self.window.connect('key-press-event', self.key_press)
            layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
            self.window.add(layout)
            heading = Gtk.Label(xalign=0)
            heading.set_markup('<span size="xx-large" weight="bold">Pulse</span>  ·  시스템 모니터')
            layout.pack_start(heading, False, False, 0)
            self.summary = Gtk.Label(label='수집 중…', xalign=0)
            self.summary.set_selectable(True)
            self.summary.set_line_wrap(True)
            layout.pack_start(self.summary, False, False, 0)
            self.ping_label = Gtk.Label(label=f'인터넷 핑 ({PING_TARGET})  ·  측정 중…', xalign=0)
            self.ping_label.set_selectable(True)
            layout.pack_start(self.ping_label, False, False, 0)
            speed_row = Gtk.Box(spacing=12)
            speed_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            self.speed_download = Gtk.Label(xalign=0)
            self.speed_download.set_markup('<b>인터넷 다운로드</b>  <span size="large">--</span>')
            self.speed_detail = Gtk.Label(label=f'{SPEED_SERVER_LABEL} · 미측정', xalign=0)
            speed_info.pack_start(self.speed_download, False, False, 0)
            speed_info.pack_start(self.speed_detail, False, False, 0)
            speed_row.pack_start(speed_info, True, True, 0)
            self.speed_button = Gtk.Button.new_with_mnemonic('인터넷 속도 측정(_S)')
            self.speed_button.set_valign(Gtk.Align.CENTER)
            self.speed_button.set_tooltip_text('외부 서버와 데이터를 주고받아 다운로드와 업로드 속도를 측정')
            self.speed_button.connect('clicked', self.start_speed_test)
            speed_row.pack_end(self.speed_button, False, False, 0)
            layout.pack_start(speed_row, False, False, 0)
            layout.pack_start(Gtk.Separator(), False, False, 0)
            label = Gtk.Label(label='전체 프로세스 · 열 제목 클릭으로 정렬 ↕ · CPU 100% = 코어 1개', xalign=0)
            layout.pack_start(label, False, False, 0)
            self.table = ProcessTable()
            self.store = self.table.store
            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
            scroll.add(self.table)
            layout.pack_start(scroll, True, True, 0)
            self.status = Gtk.Label(label='2초마다 갱신 · 창을 닫아도 상단 바에서 실행 중', xalign=0)
            layout.pack_start(self.status, False, False, 0)
            buttons = Gtk.Box(spacing=10)
            hide = Gtk.Button.new_with_mnemonic('창 숨기기(_H)')
            hide.connect('clicked', lambda *_: self.window.hide())
            leave = Gtk.Button.new_with_mnemonic('Pulse 종료(_Q)')
            leave.connect('clicked', self.exit_app)
            buttons.pack_end(leave, False, False, 0)
            buttons.pack_end(hide, False, False, 0)
            layout.pack_start(buttons, False, False, 0)
            self.indicator = Indicator.Indicator.new('pulse-monitor', str(ROOT / 'PulseWidget.png'),
                                                     Indicator.IndicatorCategory.SYSTEM_SERVICES)
            self.indicator.set_status(Indicator.IndicatorStatus.ACTIVE)
            self.indicator.set_title('Pulse Monitor')
            self.update_panel()
            menu = Gtk.Menu()
            details = Gtk.MenuItem(label='상세 정보 열기')
            details.connect('activate', lambda *_: self.do_activate())
            menu.append(details)
            self.menu_status = Gtk.MenuItem(label='수집 중…')
            self.menu_status.set_sensitive(False)
            menu.append(self.menu_status)
            self.menu_ping = Gtk.MenuItem(label=self.ping_label.get_text())
            self.menu_ping.set_sensitive(False)
            menu.append(self.menu_ping)
            self.menu_speed = Gtk.MenuItem(label='인터넷 속도 · 미측정')
            self.menu_speed.set_sensitive(False)
            menu.append(self.menu_speed)
            self.menu_speed_start = Gtk.MenuItem(label='인터넷 속도 측정')
            self.menu_speed_start.connect('activate', self.start_speed_test)
            menu.append(self.menu_speed_start)
            menu.append(Gtk.SeparatorMenuItem())
            leave_item = Gtk.MenuItem(label='Pulse 종료')
            leave_item.connect('activate', self.exit_app)
            menu.append(leave_item)
            menu.show_all()
            self.indicator.set_menu(menu)
            self.indicator.set_secondary_activate_target(details)
            if not options.background:
                self.window.show_all()
            threading.Thread(target=self.collect, daemon=True).start()
            threading.Thread(target=self.collect_ping, daemon=True).start()
            GLib.timeout_add_seconds(1, self.check_stale)

        def hide_window(self, *_):
            self.window.hide()
            return True

        def key_press(self, widget, event):
            if event.keyval == Gdk.KEY_Escape:
                return self.hide_window()
            return False

        def collect(self):
            collector = Collector()
            # Prime CPU/process delta counters before showing the first result.
            try:
                collector.sample()
            except Exception:
                pass
            while not self.stop.wait(2):
                try:
                    snapshot = collector.sample()
                    GLib.idle_add(self.update, snapshot)
                except Exception as error:
                    GLib.idle_add(self.failed, type(error).__name__)

        def collect_ping(self):
            while not self.stop.is_set():
                latency, error = measure_ping()
                GLib.idle_add(self.update_ping, latency, error)
                if self.stop.wait(PING_INTERVAL):
                    break

        def update_ping(self, latency, error):
            if not self.stop.is_set():
                self.panel_ping = fmt(latency, 'ms')
                label = f'인터넷 핑 ({PING_TARGET})  ·  {error or fmt(latency, " ms")}'
                self.ping_label.set_text(label)
                self.menu_ping.set_label(label)
                self.update_panel()
            return False

        def update_panel(self):
            speed = '…' if self.speed_process is not None else self.panel_speed
            self.indicator.set_label(
                f'{self.panel_system}  P {self.panel_ping}  S {speed}',
                PANEL_WIDTH_HINT,
            )

        def set_speed_status(self, message):
            detail = f'{self.last_speed} · {message}' if self.last_speed else f'{SPEED_SERVER_LABEL} · {message}'
            self.speed_detail.set_text(detail)
            self.menu_speed.set_label(f'인터넷 속도 · {message}')

        def start_speed_test(self, *_):
            if self.stop.is_set() or self.speed_process is not None:
                return
            executable = shutil.which(str(ROOT / 'bin' / 'librespeed-cli')) or shutil.which('librespeed-cli')
            if not executable:
                self.set_speed_status('librespeed-cli 설치 필요')
                return
            try:
                self.speed_process = Gio.Subprocess.new(
                    [executable, '--json', '--secure', '--no-icmp', '--server', SPEED_SERVER_ID,
                     '--duration', '5', '--timeout', '5', '--telemetry-level', 'disabled'],
                    Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE,
                )
            except GLib.Error:
                self.set_speed_status('측정 프로그램 실행 실패')
                return
            self.speed_button.set_sensitive(False)
            self.menu_speed_start.set_sensitive(False)
            self.set_speed_status('측정 중…')
            self.update_panel()
            self.speed_timer = GLib.timeout_add_seconds(SPEED_TIMEOUT, self.speed_timed_out)
            self.speed_process.communicate_utf8_async(None, None, self.finish_speed_test)

        def speed_timed_out(self):
            self.speed_timer = 0
            self.speed_process.force_exit()
            return False

        def finish_speed_test(self, process, result):
            if self.stop.is_set():
                return
            timed_out = not self.speed_timer
            if self.speed_timer:
                GLib.source_remove(self.speed_timer)
                self.speed_timer = 0
            self.speed_process = None
            self.speed_button.set_sensitive(True)
            self.menu_speed_start.set_sensitive(True)
            try:
                _, report, _ = process.communicate_utf8_finish(result)
                if timed_out or not process.get_successful():
                    raise ValueError('LibreSpeed failed')
                down, up = parse_speed_result(report)
            except (ValueError, GLib.Error):
                self.set_speed_status('시간 초과' if timed_out else '측정 실패')
            else:
                speed_down, speed_up = format_speed(down), format_speed(up)
                self.speed_download.set_markup(f'<b>인터넷 다운로드</b>  <span size="large">{speed_down}</span>')
                self.last_speed = f'업로드 {speed_up} · {SPEED_SERVER_LABEL} · {time.strftime("%H:%M:%S")} 측정'
                self.speed_detail.set_text(self.last_speed)
                self.menu_speed.set_label(f'인터넷 속도 · 다운로드 {speed_down} · {self.last_speed}')
                self.panel_speed = f'↓{speed_down} ↑{speed_up}'
            self.update_panel()

        def failed(self, reason):
            self.last_update = 0
            self.status.set_text('수집 실패 · ' + reason)
            self.clear_values()
            return False

        def clear_values(self):
            self.panel_system = SYSTEM_PLACEHOLDER
            self.update_panel()
            self.menu_status.set_label('수집 실패 또는 갱신 지연')
            self.summary.set_text('수치를 읽을 수 없어 -- 로 표시 중이야.')
            self.store.clear()

        def check_stale(self):
            if self.last_update and time.monotonic() - self.last_update > 8:
                self.clear_values()
                self.status.set_text('갱신 지연 · 다음 수집 대기 중')
            return not self.stop.is_set()

        def update(self, snapshot):
            if self.stop.is_set():
                return False
            self.last_update = time.monotonic()
            self.snapshot = snapshot
            s = snapshot
            gpu = s['gpus'][0] if s['gpus'] else {}
            self.panel_system = PANEL_SYSTEM.format(
                cpu=percent(s['cpu']), gpu=percent(gpu.get('usage')),
                vram=vram_panel(gpu.get('used'), gpu.get('total')),
                ram=percent(s['ram_percent']),
            )
            self.update_panel()
            foreground = self.summary.get_style_context().get_color(Gtk.StateFlags.NORMAL)
            light_foreground = 0.2126 * foreground.red + 0.7152 * foreground.green + 0.0722 * foreground.blue > 0.5
            cpu_color, gpu_color, ram_color = USAGE_COLORS[light_foreground]
            cpu = colored_usage(f"CPU  {s['cpu']:.1f}%", cpu_color)
            ram = colored_usage(f"메모리  {s['ram_percent']:.1f}%", ram_color)
            lines = [f"{cpu}  ·  온도 {fmt(s['cpu_temp'], ' °C')}",
                     f"{ram}  ·  {s['ram_used']/2**30:.1f} / {s['ram_total']/2**30:.1f} GiB"]
            for g in s['gpus']:
                gpu_usage = colored_usage(f"GPU  {fmt(g['usage'], '%')}", gpu_color)
                lines.append(f"{escape(g['name'])}\n{gpu_usage}  ·  {fmt(g['temp'], ' °C')}  ·  {fmt(g['power'], ' W')}"
                             f"  ·  VRAM {fmt(g['used'], digits=0)} / {fmt(g['total'], ' MiB', 0)}")
            if not s['gpus']:
                lines.append(f"{colored_usage('GPU  --', gpu_color)} · NVIDIA 센서 없음 또는 읽기 실패")
            self.summary.set_markup('\n'.join(lines))
            vram = vram_panel(gpu.get('used'), gpu.get('total'))
            self.menu_status.set_label(
                f"CPU {s['cpu']:.1f}% · VRAM {vram} GiB · RAM {s['ram_percent']:.1f}%"
            )
            self.table.refresh(s['processes'])
            self.status.set_text(time.strftime('%H:%M:%S') + ' 갱신 · 2초 주기 · 닫으면 상단 바에서 실행')
            return False

        def exit_app(self, *_):
            self.stop.set()
            self.indicator.set_status(Indicator.IndicatorStatus.PASSIVE)
            self.quit()

        def do_shutdown(self):
            self.stop.set()
            if self.speed_timer:
                GLib.source_remove(self.speed_timer)
            if self.speed_process is not None:
                self.speed_process.force_exit()
            Gtk.Application.do_shutdown(self)

    app = Pulse()
    app.run(['pulse-monitor'])


if __name__ == '__main__':
    main()
