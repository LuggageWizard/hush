"""The small Hush options window (tkinter, ships with Python)."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

from hush import APP_NAME, AUTHOR, __version__
from hush.checkbox import checkbox_pixels, tk_rows
from hush.core.options import (Options, format_duration, parse_duration, parse_hotkey,
                               save_settings)
from hush.core.session import ERROR, WakeResult, append_line, append_log, log_line

ASSETS = Path(__file__).resolve().parent / "assets"
DELAY_CHOICES = ["right away", "3 seconds", "5 seconds", "10 seconds", "30 seconds"]
AUTO_WAKE_CHOICES = ["never", "15 minutes", "30 minutes", "1 hour", "2 hours", "4 hours", "8 hours"]

BG, PANEL, FG, MUTED, ACCENT = "#0f1117", "#181b24", "#e8e6e1", "#9aa0ad", "#ffc35c"


def _set_app_id() -> None:
    """Group the window under Hush's own icon on the Windows taskbar, not Python's."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LuggageWizard.Hush")
        except Exception:
            pass


def _use_checkmarks(tk, root, style) -> None:
    """Give the checkboxes a checkmark; the clam theme's own mark is a cross."""
    size = max(16, round(root.winfo_fpixels("1i") / 6))
    pictures = []
    for checked, fill, border in ((False, BG, MUTED), (True, ACCENT, ACCENT)):
        picture = tk.PhotoImage(master=root, width=size, height=size)
        picture.put(tk_rows(checkbox_pixels(size, checked, around=PANEL, fill=fill,
                                            border=border, mark="#16130c")))
        pictures.append(picture)
    root._checkbox_pictures = pictures  # keep references, or Tk drops the pictures
    off, on = pictures
    style.element_create("Hush.indicator", "image", off, ("selected", on),
                         width=size + 8, sticky="w")
    style.layout("Panel.TCheckbutton", [
        ("Checkbutton.padding", {"sticky": "nswe", "children": [
            ("Hush.indicator", {"side": "left", "sticky": ""}),
            ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [
                ("Checkbutton.label", {"sticky": "nswe"})]})]})])


def confirm_text(options: Options, screens: int) -> str:
    hotkey = parse_hotkey(options.hotkey)
    when = "" if not options.delay else f" in {format_duration(options.delay)}"
    lines = [f"All {screens} screen{'s' if screens != 1 else ''} will go black{when}.", "",
             "To wake: click or press any key.",
             f"Emergency exit: {hotkey}.",
             "Automation input (scripts, macros) won't wake the screens."]
    if options.monitors_off:
        lines += ["", "The monitors will turn off too, and take a few seconds to come back.",
                  "If one stays dark after waking, press its power button."]
    if options.max_duration:
        lines.append(f"Auto-wake after {format_duration(options.max_duration)}.")
    return "\n".join(lines)


def run_gui(options: Options, backend_factory, settings_path, log_path, extra_log=None) -> int:
    _set_app_id()
    import tkinter as tk
    from tkinter import messagebox, ttk

    from hush.platforms import UnsupportedPlatformError

    root = tk.Tk()
    root.title(APP_NAME)
    root.resizable(False, False)
    root.configure(bg=BG)
    ico = ASSETS / "hush.ico"
    if sys.platform == "win32" and ico.exists():
        try:
            root.iconbitmap(default=str(ico))
        except tk.TclError:
            pass

    try:
        backend = backend_factory()
        monitors = backend.list_monitors()
    except UnsupportedPlatformError as exc:
        messagebox.showerror(APP_NAME, str(exc))
        root.destroy()
        return 2

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10))
    style.configure("TLabel", background=BG, foreground=FG)
    style.configure("Muted.TLabel", foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Title.TLabel", font=("Segoe UI Semibold", 20))
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("Panel.TLabel", background=PANEL)
    style.configure("Panel.TCheckbutton", background=PANEL, foreground=FG)
    style.map("Panel.TCheckbutton", background=[("active", PANEL)])
    try:
        _use_checkmarks(tk, root, style)
    except tk.TclError:
        pass  # the theme's own checkboxes still work
    style.configure("TCombobox", fieldbackground=BG, background=PANEL, foreground=FG, arrowcolor=FG)
    style.map("TCombobox", fieldbackground=[("readonly", BG)], foreground=[("readonly", FG)])
    style.configure("TEntry", fieldbackground=BG, foreground=FG, insertcolor=FG)
    style.configure("Accent.TButton", background=ACCENT, foreground="#16130c",
                    font=("Segoe UI Semibold", 11), padding=(18, 8), borderwidth=0)
    style.map("Accent.TButton", background=[("active", "#ffd27f")])
    style.configure("TButton", background=PANEL, foreground=FG, padding=(14, 8), borderwidth=0)
    style.map("TButton", background=[("active", "#232735")])

    outer = ttk.Frame(root, padding=20)
    outer.configure(style="TFrame")
    style.configure("TFrame", background=BG)
    outer.grid()

    head = ttk.Frame(outer)
    head.grid(sticky="w")
    try:
        logo = tk.PhotoImage(file=str(ASSETS / "hush-48.png"))
        tk.Label(head, image=logo, bg=BG).grid(row=0, column=0, rowspan=2, padx=(0, 12))
        root._logo = logo  # keep a reference
    except tk.TclError:
        pass
    ttk.Label(head, text=APP_NAME, style="Title.TLabel").grid(row=0, column=1, sticky="w")
    ttk.Label(head, text="Black out every screen. Your automations keep running.",
              style="Muted.TLabel").grid(row=1, column=1, sticky="w")

    count = len(monitors)
    ttk.Label(outer, text=f"{count} monitor{'s' if count != 1 else ''} found",
              style="Muted.TLabel").grid(sticky="w", pady=(14, 6))

    panel = ttk.Frame(outer, style="Panel.TFrame", padding=14)
    panel.grid(sticky="ew")

    def row_label(text, r):
        ttk.Label(panel, text=text, style="Panel.TLabel").grid(row=r, column=0, sticky="w", pady=4, padx=(0, 14))

    delay_var = tk.StringVar(value=format_duration(options.delay))
    wake_var = tk.StringVar(value=format_duration(options.max_duration))
    hotkey_var = tk.StringVar(value=str(parse_hotkey(options.hotkey)))
    awake_var = tk.BooleanVar(value=options.keep_awake)
    capture_var = tk.BooleanVar(value=options.hide_from_capture)
    power_var = tk.BooleanVar(value=options.monitors_off)

    row_label("Go dark", 0)
    ttk.Combobox(panel, textvariable=delay_var, values=DELAY_CHOICES, width=16).grid(row=0, column=1, sticky="w")
    row_label("Wake by itself after", 1)
    ttk.Combobox(panel, textvariable=wake_var, values=AUTO_WAKE_CHOICES, width=16).grid(row=1, column=1, sticky="w")
    row_label("Emergency exit", 2)
    ttk.Entry(panel, textvariable=hotkey_var, width=19).grid(row=2, column=1, sticky="w")
    ttk.Checkbutton(panel, text="Keep the PC awake while hushed", variable=awake_var,
                    style="Panel.TCheckbutton").grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 2))
    ttk.Checkbutton(panel, text="Hide the black screens from screenshots and recordings",
                    variable=capture_var, style="Panel.TCheckbutton").grid(row=4, column=0, columnspan=2, sticky="w")
    ttk.Label(panel, text="(so automations that read the screen still see your apps)",
              style="Muted.TLabel", background=PANEL).grid(row=5, column=0, columnspan=2, sticky="w", padx=(22, 0))
    ttk.Checkbutton(panel, text="Turn the monitors off while hushed", variable=power_var,
                    style="Panel.TCheckbutton").grid(row=6, column=0, columnspan=2, sticky="w", pady=(2, 0))
    ttk.Label(panel, text="(no backlight glow; needs DDC/CI on in the monitor's menu)",
              style="Muted.TLabel", background=PANEL).grid(row=7, column=0, columnspan=2, sticky="w", padx=(22, 0))

    ttk.Label(outer, text="Wake: a real click or key press. Input from scripts, macros\n"
                          "and remote-control tools won't wake the screens.",
              style="Muted.TLabel", justify="left").grid(sticky="w", pady=(12, 0))

    status_var = tk.StringVar(value="")
    ttk.Label(outer, textvariable=status_var, foreground=ACCENT).grid(sticky="w", pady=(8, 0))

    buttons = ttk.Frame(outer)
    buttons.grid(sticky="e", pady=(14, 0))

    def read_options():
        new = replace(options,
                      delay=parse_duration(delay_var.get()),
                      max_duration=parse_duration(wake_var.get(), allow_never=True),
                      hotkey=str(parse_hotkey(hotkey_var.get())).lower(),
                      keep_awake=bool(awake_var.get()),
                      hide_from_capture=bool(capture_var.get()),
                      monitors_off=bool(power_var.get()))
        return new.validate()

    def run_now(opts, screens):
        result = None
        try:
            result = backend.run_overlay(opts)
            line = log_line(result)
            for path, write in ((log_path, append_log), (extra_log, append_line)):
                if path:
                    try:
                        write(path, line)
                    except Exception:
                        pass
        except Exception as exc:  # never leave the window hidden
            result = WakeResult(ERROR, f"{type(exc).__name__}: {exc}")
        finally:
            root.deiconify()
            root.lift()
        status_var.set(result.summary() if not result.warnings
                       else result.summary() + "\n" + "; ".join(result.warnings))
        if result.reason == ERROR:
            messagebox.showerror(APP_NAME, result.summary(), parent=root)

    def hush():
        nonlocal options
        try:
            opts = read_options()
        except ValueError as exc:
            messagebox.showerror(APP_NAME, f"Please fix this first: {exc}.", parent=root)
            return
        if not backend.hotkey_available(parse_hotkey(opts.hotkey)):
            messagebox.showerror(APP_NAME, f"The emergency exit {parse_hotkey(opts.hotkey)} is already used "
                                           "by another app. Please pick a different one.", parent=root)
            return
        screens = len(backend.list_monitors())
        if not messagebox.askokcancel("Hush all screens?", confirm_text(opts, screens), parent=root):
            return
        options = opts
        try:
            save_settings(settings_path, opts)
        except OSError:
            pass
        status_var.set("")
        root.withdraw()
        root.update_idletasks()
        root.after(int(opts.delay * 1000) + 150, lambda: run_now(opts, screens))

    ttk.Button(buttons, text="Quit", command=root.destroy).grid(row=0, column=0, padx=(0, 8))
    hush_btn = ttk.Button(buttons, text="Hush…", style="Accent.TButton", command=hush)
    hush_btn.grid(row=0, column=1)
    hush_btn.focus_set()
    root.bind("<Return>", lambda e: hush())
    root.bind("<Escape>", lambda e: root.destroy())

    ttk.Label(outer, text=f"{APP_NAME} {__version__} · by {AUTHOR} · MIT license",
              style="Muted.TLabel").grid(sticky="w", pady=(16, 0))

    root.mainloop()
    return 0
