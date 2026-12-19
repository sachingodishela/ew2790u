import os
import subprocess
from threading import Thread

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, GLib, Gtk

from monitor import CONTROLS, change, find_monitor, status


GROUPS = {
    "Picture": ("mode", "brightness", "contrast", "sharpness", "saturation", "gamma", "temperature"),
    "Eye care": ("blue", "bi", "sensitivity", "meter"),
    "Sound": ("volume", "mute", "audio"),
    "Source": ("input",),
}


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="BenQ EW2790U", default_width=530, default_height=740)
        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(layout)
        header = Adw.HeaderBar()
        self.heading = Adw.WindowTitle(title="BenQ EW2790U")
        header.set_title_widget(self.heading)
        self.refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Refresh and discard edits")
        self.refresh.connect("clicked", lambda *_: self.load())
        header.pack_start(self.refresh)
        layout.append(header)
        self.page = Adw.PreferencesPage(vexpand=True)
        layout.append(self.page)
        self.rows = {}
        self.widgets = {}
        self.pending = {}
        self.device = None
        self.busy = True
        for title, names in GROUPS.items():
            group = Adw.PreferencesGroup(title=title)
            self.page.add(group)
            for name in names:
                control = CONTROLS[name]
                row = Adw.ActionRow(title=control.title)
                if isinstance(control.values, int):
                    widget = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, control.values, 1)
                    widget.set_size_request(190, -1)
                    widget.set_digits(0)
                    widget.set_draw_value(True)
                    widget.set_value_pos(Gtk.PositionType.RIGHT)
                    widget.connect("value-changed", self.edited, name)
                else:
                    widget = Gtk.DropDown.new_from_strings(list(control.values))
                    widget.connect("notify::selected", lambda w, _, key=name: self.edited(w, key))
                widget.set_valign(Gtk.Align.CENTER)
                widget.set_tooltip_text(control.title)
                row.add_suffix(widget)
                row.set_activatable_widget(widget)
                self.rows[name] = row
                self.widgets[name] = widget
                group.add(row)
        footer = Gtk.Box(spacing=12, margin_start=16, margin_end=16, margin_top=12, margin_bottom=12)
        self.message = Gtk.Label(wrap=True, xalign=0, hexpand=True)
        self.allow = Gtk.Button(label="Allow access", visible=False)
        self.allow.connect("clicked", lambda *_: self.load(grant=True))
        self.apply = Gtk.Button(label="Apply", css_classes=["suggested-action"])
        self.apply.connect("clicked", lambda *_: self.load(edits=self.pending.copy()))
        for widget in (self.message, self.allow, self.apply):
            footer.append(widget)
        layout.append(footer)
        self.load()

    def edited(self, widget, name):
        if self.busy:
            return
        control = CONTROLS[name]
        if isinstance(control.values, int):
            requested = str(round(widget.get_value()))
        else:
            requested = widget.get_selected_item().get_string()
        if requested == control.display(self.readings[name][0]):
            self.pending.pop(name, None)
        else:
            self.pending[name] = requested
        self.update_rows()
        if "input" in self.pending:
            self.message.set_text("Switching inputs can disconnect this computer.")
        elif "mode" in self.pending:
            self.message.set_text("Apply the picture mode before editing other settings.")
        else:
            self.message.set_text(f"{len(self.pending)} pending" if self.pending else "")

    def update_rows(self):
        self.apply.set_sensitive(bool(self.pending))
        for name, row in self.rows.items():
            separate = name in ("mode", "input") or "mode" in self.pending or "input" in self.pending
            row.set_sensitive(name in self.readings and
                              (not self.pending or not separate or name in self.pending))

    def load(self, edits=None, grant=False):
        self.busy = True
        self.page.set_sensitive(False)
        self.refresh.set_sensitive(False)
        self.apply.set_sensitive(False)
        self.allow.set_visible(False)
        self.message.set_text("Applying changes..." if edits else "Connecting...")
        previous = self.device

        def worker():
            port, device, readings, message = "", None, {}, ""
            try:
                port, device = find_monitor()
                if (grant or edits) and device != previous:
                    raise OSError("Monitor connection changed. Refresh first.")
                if grant:
                    subprocess.run(["/usr/bin/pkexec", "/usr/bin/setfacl", "-m",
                                    f"u:{os.getuid()}:rw", str(device)], check=True)
                if not device.exists():
                    raise OSError("I2C device missing. Load the i2c-dev kernel module.")
                if not os.access(device, os.R_OK | os.W_OK):
                    raise OSError(f"Allow your account access to {device} until the device is recreated.")
                if edits:
                    try:
                        for key, requested in edits.items():
                            result = change(device, key, requested)
                        message = result if "input" in edits else "Changes applied."
                    except (OSError, ValueError) as error:
                        message = f"Stopped at {key}: {error}"
                if not edits or "input" not in edits:
                    readings = status(device)
            except subprocess.CalledProcessError:
                message = "Device access was not granted."
            except (OSError, ValueError) as error:
                message = str(error)
            GLib.idle_add(self.loaded, port, device, readings, message)

        Thread(target=worker, daemon=True).start()

    def loaded(self, port, device, readings, message):
        self.device = device
        self.heading.set_subtitle(f"{port}  /  {device}" if port else "")
        self.readings = readings
        self.pending.clear()
        for name, widget in self.widgets.items():
            self.rows[name].set_subtitle("" if name in readings else "Unavailable")
            if name not in readings:
                continue
            value, maximum = readings[name]
            options = CONTROLS[name].values
            if isinstance(options, int):
                widget.set_range(0, maximum)
                widget.set_value(value)
            else:
                values = list(options.values())
                widget.set_selected(values.index(value) if value in values else Gtk.INVALID_LIST_POSITION)
        self.update_rows()
        self.page.set_sensitive(bool(readings))
        self.refresh.set_sensitive(True)
        self.allow.set_visible(bool(device and device.exists() and not os.access(device, os.R_OK | os.W_OK)))
        self.message.set_text(message or "Edit settings, then apply.")
        self.busy = False


def run():
    app = Adw.Application(application_id="local.ew2790u.Controls")

    def activate(app):
        window = app.get_active_window() or Window(app)
        window.present()

    app.connect("activate", activate)
    return app.run([])
