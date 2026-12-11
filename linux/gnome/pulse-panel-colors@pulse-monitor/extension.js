import GLib from 'gi://GLib';
import Pango from 'gi://Pango';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const COLORS = [[0x82, 0xcf, 0xff], [0x8b, 0xef, 0x9a], [0xc9, 0xa6, 0xff], [0xff, 0xb7, 0x66]];
const USAGE = /^(C (?:\d+|--))(  )(G (?:\d+|--))(  )(V (?:\d+(?:\.\d+)?\/\d+(?:\.\d+)?|--))(  )(R (?:\d+|--))(?=  |$)/;

export default class PulsePanelColors extends Extension {
    enable() {
        this._findLabel();
        this._watch = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 1, () => {
            this._findLabel();
            return GLib.SOURCE_CONTINUE;
        });
    }

    disable() {
        GLib.source_remove(this._watch);
        this._watch = 0;
        this._detachLabel();
    }

    _findLabel() {
        // AppIndicators owns the label and may replace it when Pulse restarts.
        const indicator = Object.values(Main.panel.statusArea).find(
            item => item?._indicator?.id === 'pulse-monitor');
        const widget = indicator?._label;
        const label = widget?.get_stage() ? widget.get_clutter_text() : null;
        if (label === this._label)
            return;

        this._detachLabel();
        if (!label)
            return;
        widget.ensure_style();
        this._widget = widget;
        this._label = label;
        this._textChanged = label.connect('notify::text', () => this._applyColors());
        this._styleChanged = widget.connect_after('style-changed', () => this._readStyle());
        this._destroyed = widget.connect('destroy', () => {
            this._label = null;
            this._widget = null;
            this._baseAttributes = null;
        });
        this._readStyle();
    }

    _detachLabel() {
        if (!this._label)
            return;
        this._label.disconnect(this._textChanged);
        this._widget.disconnect(this._styleChanged);
        this._widget.disconnect(this._destroyed);
        this._label.set_attributes(this._baseAttributes);
        this._label = null;
        this._widget = null;
        this._baseAttributes = null;
    }

    _readStyle() {
        // St.Label provides the theme foreground and other text attributes here.
        this._baseAttributes = this._label.get_attributes()?.copy() ?? null;
        this._applyColors();
    }

    _applyColors() {
        if (!this._widget?.get_stage())
            return;
        const match = USAGE.exec(this._label.get_text());
        if (!match) {
            this._label.set_attributes(this._baseAttributes);
            return;
        }

        const attributes = this._baseAttributes?.copy() ?? new Pango.AttrList();
        let start = 0;
        for (const [index, [red, green, blue]] of COLORS.entries()) {
            const end = start + match[index * 2 + 1].length;
            const color = Pango.attr_foreground_new(red * 257, green * 257, blue * 257);
            color.start_index = start;
            color.end_index = end;
            attributes.change(color);
            start = end + (match[index * 2 + 2]?.length ?? 0);
        }
        this._label.set_attributes(attributes);
    }
}
