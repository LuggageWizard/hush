"""Command-line entry point: `hush`, `python -m hush`, or the Start-menu shortcut."""

from __future__ import annotations

import sys
import time

from hush.core.options import (build_parser, load_settings, log_file, options_from_args,
                               parse_hotkey, settings_file)
from hush.core.session import ERROR, append_line, append_log, log_line
from hush.platforms import UnsupportedPlatformError, get_backend


def _say(text: str, stream=None) -> None:
    stream = stream or sys.stdout
    if stream is not None:  # pythonw has no console
        try:
            print(text, file=stream, flush=True)
        except OSError:
            pass


def main(argv=None, backend_factory=get_backend, sleep=time.sleep, settings_path=None,
         log_path=None, stdout=None, stderr=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings_path = settings_path or settings_file()
    log_path = log_path or log_file()
    try:
        options = options_from_args(args, load_settings(settings_path))
    except ValueError as exc:
        parser.error(str(exc))

    if not (args.now or args.list_monitors):
        # Without --now, flags only pre-fill the window; --log still applies.
        from hush.gui import run_gui
        return run_gui(options, backend_factory, settings_path, log_path, extra_log=args.log)

    try:
        backend = backend_factory()
    except UnsupportedPlatformError as exc:
        _say(f"hush: {exc}", stderr or sys.stderr)
        return 2

    if args.list_monitors:
        for i, rect in enumerate(backend.list_monitors(), 1):
            _say(f"Monitor {i}: {rect.describe()}", stdout)
        return 0

    if options.delay:
        _say(f"Going dark in {options.delay:g} seconds...", stdout)
        sleep(options.delay)

    hotkey = parse_hotkey(options.hotkey)

    def ready(rects):
        _say(f"Hushed {len(rects)} screen{'s' if len(rects) != 1 else ''}. "
             f"Click or press any key to wake. Emergency exit: {hotkey}.", stdout)

    result = backend.run_overlay(options, on_ready=ready)
    line = log_line(result)
    for path, write in ((log_path, append_log), (args.log, append_line)):
        if not path:
            continue
        try:
            write(path, line)
        except (OSError, ValueError) as exc:
            _say(f"hush: couldn't write the log {path}: {exc}", stderr or sys.stderr)
    _say(result.summary(), stdout if result.reason != ERROR else (stderr or sys.stderr))
    for w in result.warnings:
        _say(f"Warning: {w}", stderr or sys.stderr)
    return 1 if result.reason == ERROR else 0


def gui_main() -> int:
    """Entry point for the windowed launcher (no console)."""
    return main([])


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
