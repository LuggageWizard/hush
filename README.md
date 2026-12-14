<p align="center"><img src="hush/assets/hush.svg" width="96" alt="Hush icon: a dark screen with a small glowing dot"></p>

# Hush

**Black out every monitor while your automations keep running.** A real click or
key press wakes the screens. Clicks and key presses sent by scripts, macros and bots
don't, so your automation can't wake them by accident.

Free and open source (MIT). Windows today; the core is kept apart from the
Windows code so Mac and Linux can be added later.

## What it does

- Covers **every monitor** with a pure black window, including portrait monitors
  and ones placed left of or above the main screen.
- **Turns the monitors off too** (on by default), so there's no backlight glow. A monitor
  that can't be switched off this way gets its brightness set to 0 instead, then put back
  when you wake it. See [Turning the monitors off](#turning-the-monitors-off).
- **Automation keeps working underneath.** The black windows are click-through and
  never take focus, so scripted clicks and typing still reach your apps.
- **Hidden from screenshots** (on by default). Automations that read the screen still
  see your apps, not black. Turn this off if you want recordings to show black.
- **Only real input wakes it.** Windows marks software-generated input as *injected*;
  Hush ignores it. The click or key that wakes the screens is swallowed, so it doesn't
  also land in the app underneath. Moving the mouse doesn't wake the screens.
- **Keeps the PC awake** while hushed (optional), so long jobs aren't stopped by sleep.
- **Emergency exit hotkey** (default **Ctrl+Alt+Shift+H**) and optional **auto-wake** timer.
- A small options window with a confirm step, plus a command line for scripts.

## Download Hush.exe

Download `Hush.exe` from the
[latest release](https://github.com/LuggageWizard/hush/releases/latest) and double-click
it. There's nothing to install, and you don't need Python.

Windows may show "Windows protected your PC" because the file isn't code-signed. Click
**More info**, then **Run anyway**.

## Install from source

You need [Python 3.10 or newer](https://www.python.org/downloads/) for Windows
(tick "Add python.exe to PATH" in the installer). Hush uses only Python's standard
library: nothing else to install.

1. Download Hush (**Code → Download ZIP** on GitHub) and unzip it somewhere permanent,
   for example `C:\Users\<you>\Apps\Hush`.
2. Add it to the Start menu: in that folder, right-click
   `scripts\install-start-menu.ps1` → **Run with PowerShell**, or run
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\install-start-menu.ps1
   ```
3. Open **Hush** from the Start menu.

To remove the shortcut, run `scripts\uninstall-start-menu.ps1`. Settings live in
`%APPDATA%\Hush`.

Prefer a command? `pip install .` in the Hush folder adds a `hush` command.

## Use

**Window:** open Hush, pick your options, click **Hush…**, read the confirm box and
click **OK**. To wake the screens, click or press any key.

| Option | What it does |
| --- | --- |
| Go dark | Right away, or after a few seconds so you can step back |
| Wake by itself after | Never, or a time limit (15 minutes to 8 hours, or type your own like `90m`) |
| Emergency exit | The hotkey that always ends Hush (needs Ctrl, Alt or Win) |
| Keep the PC awake | Stops Windows sleeping or turning the monitors off while hushed |
| Hide from screenshots | Leaves the black screens out of screenshots and recordings |
| Turn the monitors off | Puts each monitor into standby while hushed, or dims it if it has no standby |

**Command line** (no window, no confirm step; starts from the settings saved in the window):

```text
python -m hush --now                      go dark right away
python -m hush --now --delay 5s --max 2h  wait 5 s, wake by itself after 2 hours
python -m hush --now --hotkey ctrl+alt+q  use a different emergency exit
python -m hush --now --allow-sleep        let the PC sleep as usual
python -m hush --now --show-in-screenshots
python -m hush --now --keep-monitors-on   only show black; leave the monitors' power alone
python -m hush --list-monitors            show the monitors Hush will cover
python -m hush --now --log hush.txt       also write the wake reason to a file
python -m hush --help                     all options
```

Times accept `30`, `30s`, `5m`, `1h30m`, `2 hours` and so on. Every hush adds one
line to `%APPDATA%\Hush\hush.log` saying how it ended.

## Turning the monitors off

A black picture still glows, because the monitor's backlight stays on. So Hush also asks
each monitor to go into standby, using DDC/CI, the control channel in the video cable.

- If a monitor can't do standby, Hush sets its **brightness to 0** instead. That is dim,
  not fully dark. The old brightness comes back on wake.
- After a wake, the monitors can take a few seconds to light up.
- If a monitor does neither, look for **DDC/CI** in its own on-screen menu and turn it on.
  Some TVs, docks and adapters don't pass DDC/CI through.
- If a monitor stays dark after waking, press its power button.
- To leave the monitors alone, untick **Turn the monitors off while hushed**, or use
  `--keep-monitors-on`.

Tested on two monitors, with a 60-second hush. Both came back at their old brightness,
and Windows didn't move any windows.

| Monitor | Result |
| --- | --- |
| Dell U2419H | Fully dark (standby) |
| ASUS VG27AQ5A | Dim, not fully dark: it doesn't list standby among its DDC/CI power modes |

## Safety exit

You can't get locked out:

1. **Any real click or key press** wakes the screens.
2. **The emergency exit hotkey** (default **Ctrl+Alt+Shift+H**) works even if Windows
   stops delivering input to Hush. Hush refuses to start if another app already owns
   that hotkey.
3. **Auto-wake** ends a hush after the time you set.
4. **Ctrl+Alt+Delete** always shows its menu above Hush; choose **Sign out** (or the
   power button → **Restart**) as a last resort. Task Manager opened from there stays
   *behind* the black screens, so it won't help.

## How it works

| Piece | How |
| --- | --- |
| Black screens | One borderless, always-on-top, layered window per monitor, positioned in physical pixels (per-monitor DPI aware), made click-through with `WS_EX_TRANSPARENT` |
| Real vs automated input | Low-level mouse and keyboard hooks; events with `LLMHF_INJECTED` / `LLKHF_INJECTED` (or the lower-integrity variants) are ignored |
| Hidden from capture | `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` (Windows 10 2004+) |
| Staying in charge | Hooks reinstalled every 5 s; windows kept on top every second; monitors re-checked every 2 s |
| Keep awake | `SetThreadExecutionState` |
| Monitors off | DDC/CI through `dxva2.dll`: power mode (VCP `D6`) to standby, or brightness (VCP `10`) to 0. Runs on its own thread, so a slow monitor can't hold up input |

Code layout:

```text
hush/core/        platform-neutral: wake rules, options, monitor layout and power, session timing
hush/platforms/   one backend per OS (windows.py and windows_ddc.py today) behind a small interface (base.py)
hush/gui.py       the options window (tkinter)
hush/cli.py       command line
tools/            icon generator
tests/            unit tests (python -m unittest discover -s tests -t .)
```

To add Mac or Linux, implement `hush.platforms.base.Backend` (`list_monitors`,
`hotkey_available`, `run_overlay`) and return it from `hush.platforms.get_backend`.

## Limits

- The mouse pointer stays visible over the black screens (on a monitor that is only dimmed).
- Some monitors can only be dimmed, not turned off.
- Input from remote-desktop tools and the on-screen keyboard counts as automation,
  so it won't wake the screens; use the emergency hotkey or auto-wake.
- Some Windows UI (the Start menu, notifications) can still appear on top.
- Windows only for now.

## Why I built this

I leave long automations running on my PC, and I wanted the monitors dark while
they work: no glow in the room and nothing on screen for anyone walking past.
Letting Windows turn the monitors off or locking the PC can interrupt that kind of work, and
ordinary screen blankers wake up on any input, including the automation's own
clicks. Hush blacks
everything out, ignores the automation's input, and still wakes the moment
a person touches the mouse or keyboard.

## Development

```powershell
python -m unittest discover -s tests -t . -v   # run the tests
python tools\make_icon.py                       # redraw hush\assets\hush.ico and PNGs
```

Tests run on Windows in GitHub Actions on every push.

To build the single-file `dist\Hush.exe`, run this in the Hush folder:

```powershell
python -m pip install pyinstaller
python -m PyInstaller --onefile --windowed --name Hush --icon hush\assets\hush.ico --add-data "hush\assets;hush\assets" --paths . hush\cli.py
```

## License

[MIT](LICENSE) © 2026 LuggageWizard
