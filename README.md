<div align="center">

# 殺 KILL MODE DESKTOP

### Theme: **Mugen (無限)**: the red eye

**An animated, interactive desktop for Windows 11.**
A living wallpaper that watches you, a hidden-away launcher, live system vitals and a full
black-and-blood-red makeover for Windows and your apps, all from one portable folder.

[Install](#-install) · [Using it](#-using-it) · [Customise](#-make-it-yours) ·
[Themes](#-themes-whats-coming) · [Request a theme](#-request-a-theme) ·
[Support](#-support-the-project) · [FAQ](#-troubleshooting--faq)

![Kill Mode](docs/screenshots/kill.jpg)

</div>

---

## 👁 What is this?

Kill Mode Desktop turns your Windows desktop into a single piece of art you can actually use.
It comes in two parts:

| Part | What it is |
|---|---|
| **The core** | A small helper program, a one-click setup, the app dock, the SYS settings panel, autostart, a failsafe off switch, and the bridge that lets the wallpaper see your PC. |
| **A theme** | The look: an animated wallpaper for [Lively Wallpaper](https://github.com/rocksdanister/lively), plus optional matching styles for Windows, the taskbar, Start menu, Opera GX, Steam and Discord. |

**This release is the first theme, Mugen.** A giant red eye sits in the middle of your main
screen:
- In **Passive** it drifts lazily and follows your mouse.
- In **Kill Mode** it tears open with a shockwave and a spinning six-blade shutter, and your app
  dock rises.
- In **Sleep** it closes and leaves only smoke, embers and the time.

More themes are coming as separate releases on the same core ([see below](#-themes-whats-coming)).

> **Everything runs on your PC.** No account, no subscription, no cloud, no tracking. The only
> thing it fetches from the internet is the weather for the city you choose
> ([details](#-privacy--safety)).

---

## 🖼 Screenshots

| Kill Mode | Passive |
|---|---|
| ![Kill](docs/screenshots/kill.jpg) | ![Passive](docs/screenshots/passive.jpg) |
| **App dock open** | **Second screen (vitals shown)** |
| ![Dock](docs/screenshots/fan.jpg) | ![Side](docs/screenshots/side.jpg) |
| **SYS → DOCK editor** | |
| ![SYS](docs/screenshots/sys_dock.jpg) | |

---

## ✨ Features

**The wallpaper (Mugen)**
- **Three modes:**
  - **Passive:** a calm eye that drifts slowly.
  - **Kill:** full HUD, with a cinematic ignition every time you enter it.
  - **Sleep:** near-black, just the clock.
- **The eye is GPU-rendered:**
  - Real eyelids and blinks.
  - Saccade eye movement: it snaps to your mouse and glances around the room on its own.
  - A forged crest that transforms only when the mode changes.
- **Atmosphere:** embers rising and ash falling behind the eye, ink smoke, rain streaks and
  scanlines.
- **Real dawn:** a red glow builds around your actual local sunrise.
- **Multi-monitor:**
  - The eye goes on your widest screen.
  - Other screens get a smoke scene with a huge kanji, a clock and weather, plus vitals on
    click.

**The core**
- **Mode hotkey:** tap **Numpad 7 + Numpad 4** together to cycle Passive → Kill → Sleep. It works
  even inside games.
- **App dock (Kill Mode):** up to 6 categories along the bottom. Click one and its apps rise
  above it; click an app to launch it. It reports **LAUNCHING → ONLINE** (or **FAILED**).
- **Favourites strip (Passive):** one-click launch for your top apps.
- **Active windows list:** jump to any open window, handy when the taskbar is hidden.
- **Live vitals:** CPU, GPU, RAM, VRAM, temperatures, network speed, VPN status and now playing.
- **Game-friendly:**
  - A screen stops drawing completely while a window covers it (maximized, fullscreen or
    borderless), so games get the whole GPU.
  - Each screen decides for itself.
- **AFK sleep:** after 10 minutes without keyboard or mouse input it sleeps, and your next input
  brings it back.
- **SYS panel:** every setting on the wallpaper itself, including the failsafe and an
  **EMERGENCY STOP**.
- **Portable:** the whole thing lives in one folder on any drive. After a Windows reinstall you
  run `START_HERE.bat` again and it's back in a minute.

**Optional theme pack (all opt-in)**
- **Windows:** dark mode with a blood-red accent, red animated cursors, quiet UI sounds, the lock
  screen picture.
- **Windhawk styles:**
  - A solid black auto-hide taskbar with red accents.
  - Themed Start menu, notification centre and File Explorer.
- **Opera GX:** a mod with colours, wallpaper and soft UI sounds.
- **Steam:** colours for Millennium + SpaceTheme.
- **Discord:** a theme for Vencord.

**Voice (experimental, off by default)**
- Hold Numpad 7+4 and say "open steam", "activate kill mode", "show vitals"…
- It runs fully offline with Whisper, and asks "Did you mean…?" instead of guessing.

---

## 💻 Requirements

| | |
|---|---|
| **Windows** | Windows 11 (Windows 10 mostly works; the Windhawk styles are Windows 11 only) |
| **Lively Wallpaper** | Free. Use the **installer from the official GitHub**, [rocksdanister/lively → Releases](https://github.com/rocksdanister/lively/releases), not the Microsoft Store version |
| **Disk space** | About 150 MB (about 800 MB with voice) |
| **Internet** | First setup only (downloads a private copy of Python, about 11 MB). Weather after that, if you set a city |
| **Keyboard** | A number pad for the hotkey. Without one, use the on-screen mode buttons |
| **GPU** | Anything from the last ~8 years. It pauses itself when covered |

You do **not** need to install Python, Node or anything else; setup brings its own private copy
of Python inside the folder.

---

## 🚀 Install

### Quick version
1. Install **Lively Wallpaper** from its [official GitHub releases](https://github.com/rocksdanister/lively/releases).
2. Download the latest **Kill Mode release zip** from this repo's
   [Releases](../../releases) page and unzip it anywhere, for example `D:\KillMode`.
3. Double-click **`START_HERE.bat`** and follow the prompts.

### Step by step

**1. Put the folder somewhere permanent.**
Unzip so you have `...\KillMode\START_HERE.bat`. Any drive works. If you move the folder later,
run START_HERE again and it re-points everything.

**2. Run `START_HERE.bat`.**
A red-and-black window walks through each step. Every step is checked first and **skipped if
it's already done**, so it's safe to run any time. Windows will ask for permission once or twice;
click **Yes**.

| Step | What happens | What you do |
|---|---|---|
| 1. Portable Python | Downloads a private Python into `runtime\` and runs a self-test (every line should say PASS) | Wait |
| 2–3. Voice | **Skipped** unless you ran `START_HERE.bat -Voice` | Nothing |
| 4. Start at login | Creates Task Scheduler entries and starts the helper | Click **Yes** |
| 5. Windows theme | Asks first | **N** the first time (test the basics), **Y** later if you want the full look |
| 6. Wallpaper | Builds `KillMode_Wallpaper.zip`, finds or offers to install Lively, opens both | Follow the on-screen steps below, then **Y** |
| 7. Helper check | Makes sure the helper is running and answering | Nothing |

At the end you get a summary (OK / DONE / SKIPPED / FAILED), also saved to
`logs\setup_report.txt`.

**3. Put the wallpaper on (one time).**
1. Drag **`KillMode_Wallpaper.zip`** into Lively's window. "Kill Mode - Mugen" appears in the
   library.
2. With more than one screen: click the **screen icon** at the top right of Lively and choose
   **Per screen**.
3. Select each screen and click Kill Mode. The eye goes on your widest screen automatically; the
   others get the side scene.
4. **Lively → Settings → Start with Windows: On.**

Closing Lively's window only hides it to the tray. That's normal; it has to keep running to show
the wallpaper.

**4. Set your city (optional).**
Click **SYS** (bottom-left) → **WEATHER CITY** and type your city in the box that opens. Weather
and the real-sunrise glow switch on.

**5. Check it works.**
- [ ] No "HELPER LINK DOWN" message at the top of the screen.
- [ ] **Numpad 7+4** cycles Passive → Kill → Sleep (or use the buttons next to SYS).
- [ ] In Kill Mode, click a dock category, then an app. It launches and shows ONLINE.
- [ ] **SYS** opens the settings panel.

---

## 🎮 Using it

| Do this | What happens |
|---|---|
| Tap **Numpad 7 + 4** together | Passive → Kill → Sleep → Passive |
| **PASSIVE / KILL / SLEEP** buttons (next to SYS) | Switch mode with the mouse |
| Kill Mode: click a **dock category** | Its apps rise in a row above it. Click one to launch it |
| Kill Mode: the **+ ADD** tile | Windows file picker: add any program to that category |
| Kill Mode: the **ACTIVE** list | Click a window to bring it to the front |
| Passive: the **favourites strip** | One-click launch |
| Click the **second screen** | Shows or hides the floating vitals |
| Sleep: click the **time** | Wakes up to Passive |
| **TASKBAR** button | Locks the Windows taskbar away, or brings it back |
| **SYS** button | The settings panel |
| Mouse to the bottom edge | The auto-hide taskbar slides up (tray icons included) |

**Voice (only if you installed it with `-Voice`).** Turn it on with SYS → SYSTEM → VOICE, then
hold Numpad 7+4 while speaking:
- "Activate Kill Mode" / "Passive Mode" / "Sleep Mode"
- "Open Steam", "Open Discord", or any app in your dock
- "Open games" (or any category name)
- "Show vitals" / "Hide vitals", "Open settings" / "Close settings"

---

## 🛠 Make it yours

Everything is on the **SYS** panel. No file editing needed.

### SYSTEM tab
| Row | What it does |
|---|---|
| START AT LOGIN | Kill Mode starts when you sign in (on/off) |
| WINDHAWK AT LOGIN | Starts portable Windhawk at sign-in (only if you set it up) |
| TASKBAR | Locked away / auto-hide |
| VOICE | Voice commands on/off (needs the `-Voice` install) |
| WEATHER CITY | Type your city. Weather plus the real-sunrise glow |
| START MODE | The mode it starts in |
| RESCAN APPS · CONFIG · LOG · LIVELY | Find newly installed apps · open the settings folder · open the log · open Lively's window |
| RESTART · QUIT · EMERGENCY STOP | Click twice to confirm |

### DOCK tab: your categories
- **Count:** anywhere from **0 to 6** categories. With 0, the dock disappears for a clean desktop.
- **Per category:**
  - Click the **kanji** to cycle through 20 symbols.
  - **RENAME** opens a small box to type in.
  - **◀ ▶** moves the category; **✕** (click twice) removes it.
- **Apps:**
  - **✕ on an app chip** takes it out of the dock. It's kept, just unsorted.
  - **+ APP** drops any other app in, or **BROWSE** for a program file.
- **+ NEW CATEGORY** adds one.

Removing a category never deletes apps. They're kept as "unsorted" and voice can still open
them.

### WIDGETS tab: what's on screen
- **Show or hide:** status readout, clock, active windows, app dock, favourites, mode and taskbar
  buttons, side-screen kanji, side clock and weather, embers and ash, scanlines.
- **MODE LOCK:** off, **Passive 24/7** or **Kill 24/7**. While locked, nothing can change the mode.
- **AFK SLEEP:** off, 5, 10, 15, 30 or 60 minutes.

The SYS button itself can't be hidden, so you can never lock yourself out.

### More
- **Lively → Customise** (per screen): screen role, effect intensity, rain, eye tracking, kanji,
  24-hour clock, dawn glow.
- **`config\settings.json`:** favourites, hotkey timing and other advanced settings. Restart the
  helper after editing.
- **`config\events.json`:** your own dates (birthdays, release days) shown on the side screen.
  `MM-DD` repeats yearly.

---

## 🎨 The optional theme pack

None of this is needed for the wallpaper. Each piece is optional, and the steps are in
[`theme/README.md`](theme/README.md).

| Piece | Needs | What you get |
|---|---|---|
| **Windows look** | Nothing; it's built in (`START_HERE.bat -Theme`) | Dark mode, blood-red accent, red animated cursors, quiet sounds, lock-screen picture. Undo: `setup\3_apply_theme.bat -Restore` |
| **Taskbar / Start / notifications / Explorer** | [Windhawk](https://windhawk.net) (free) | A solid black auto-hide taskbar with red accents, plus a themed Start menu, notification centre and File Explorer |
| **Opera GX** | Opera GX | A mod with colours, the eye wallpaper and soft UI sounds |
| **Steam** | [Millennium](https://steambrew.app) + SpaceTheme | Black and blood-red colours |
| **Discord** | [Vencord](https://vencord.dev) | A black and blood-red theme. Note: Discord's terms don't allow client mods; your choice, your risk |

---

## 🔄 Updating

1. Download the new release zip and unzip it **over** your Kill Mode folder (replace files). Your
   settings and categories stay.
2. Run **`RESTART_HELPER.bat`**. START_HERE also does this automatically if it spots an
   out-of-date helper.
3. If the release notes say the wallpaper changed, drag the new `KillMode_Wallpaper.zip` into
   Lively and apply it to your screens again.

---

## 🛑 Turning it off / uninstalling

Pick whichever you can reach. They get stronger as you go down:

| How | What it does |
|---|---|
| **SYS → START AT LOGIN → OFF** | Won't start next sign-in |
| **SYS → QUIT HELPER** (click twice) | Stops the helper now |
| **SYS → EMERGENCY STOP** (click twice) | Autostart off for everything, wallpaper closed, normal taskbar back, helper quits |
| **`STOP_KILLMODE.bat`** | Same as Emergency Stop, but works even if the helper is broken |

**To uninstall completely:**
1. Run `STOP_KILLMODE.bat`.
2. Run `setup\2_install_tasks.bat -Remove`, which deletes the Task Scheduler entries.
3. Run `setup\3_apply_theme.bat -Restore` if you applied the Windows look. It restores your
   original settings from the backup it made.
4. Remove Kill Mode from Lively's library.
5. Delete the folder.

Nothing else is left behind.

---

## 🔒 Privacy & safety

- **No telemetry, no accounts, no ads.**
- **The helper only listens on your own PC** (`127.0.0.1`, port 47474). Websites can't send it
  commands; only the wallpaper can.
- **Internet use:**
  - The weather (and city lookup) from [Open-Meteo](https://open-meteo.com), which is free and
    needs no key, only if you set a city.
  - First-time setup downloads Python from python.org and packages from PyPI.
- **Why it asks for admin once.** The login task runs the helper with admin rights so the 7+4
  hotkey still works over games that run as admin. Apps you launch from the dock still open
  **normally (not as admin)**.
- **Voice** (if installed) runs fully offline. The microphone only records **while you hold**
  7+4.
- **Logs** stay in `logs\` on your PC. If you send one for a bug report, check it first: it
  contains app names and window titles.

---

## 🧯 Troubleshooting / FAQ

**"HELPER LINK DOWN" at the top of the screen**
- Run `start_helper.bat`.
- Check that Lively's **Helper port** (Customise) matches `port` in `config\settings.json`
  (default 47474).
- `logs\helper.log` shows why it's not connecting.

**Buttons light up on hover but clicks do nothing**
- Lively sometimes stops passing clicks. Kill Mode has a backup route for this, and the log shows
  `backup click` lines when it's used.
- If clicks still fail: Lively → Settings → **Wallpaper input: Mouse**, then re-apply the
  wallpaper.

**The hotkey does nothing**
- It needs the helper started by the login task (admin) to work over admin games. Run START_HERE
  again.
- No numpad? Use the on-screen mode buttons.

**An app shows FAILED but it opened**
- Some apps launch through another program. Add its real `.exe` name to that app's
  `"processes"` list in `config\apps.json`.

**My frame rate drops in games**
- The wallpaper stops drawing on any screen a window fully covers, and the log says
  "Main screen covered by …".
- Windowed (not maximized) games leave the wallpaper visible, so it keeps animating. Maximize
  the game or use borderless.

**Can the lock screen be animated?**
- Windows only allows a still picture there (Kill Mode sets one).
- The closest option is Lively's own **screensaver** setting showing Kill Mode when idle.

**"The requested operation cannot be performed on a file with a user-mapped section open"**
- Windows is holding a cursor or sound file while you unzip an update. Click **Skip** for that
  file; updates use new file names where it matters.

**Something else?** Open an issue with the **Bug report** template and attach
`logs\setup_report.txt` and `logs\helper.log`.

---

## 🧭 Themes: what's coming

Each theme is its own release on the same core: same helper, same dock, same SYS panel, a
completely different world. They're built one at a time, roughly in this order:

| Theme | The idea |
|---|---|
| **Mugen** 無限 *(this release)* | The red eye. Black, blood red, embers and smoke |
| **Kanji Rain** | Falling green kanji code. In place of the eye, a **working terminal window** in the middle of the screen: type commands to launch apps, switch modes, check vitals and run helper commands, with a DOS-box feel |
| **Grid Runner** | A neon programs-vs-users grid with a hacker vibe. Includes a **playable light-trail arena game** right on the wallpaper, on a grid filling about 70 % of the screen from the centre out |
| **Neon Drift** | 90s Japanese street racing in a neon arcade style: mountain passes at night, tuner cars, CRT glow and arcade-cabinet HUD |
| **Liminal** | An endless, empty, yellow-lit office hallway with buzzing lights, and something that sometimes peeks around the corners |

Release dates depend on support and free time. Watch or star the repo to hear when one lands.

---

## 💡 Request a theme

Got an idea? Open a **[Theme request](../../issues/new/choose)**. The template asks for:
- **The vibe:** a few words plus reference pictures (links are fine).
- **Colours:** main, accent and background.
- **The centrepiece:** what replaces the eye (a character-free scene, a widget, a game, a
  terminal…).
- **Modes:** what changes between Passive, Kill and Sleep.
- **Second screen:** what it should show.
- **Sounds and cursors:** wanted or not.
- **App themes:** Opera GX, Steam, Discord, or none.

The more detail, the better. Requests with reference images and a clear centrepiece get built
first.

**Rules for requests:** original designs only. No reproductions of copyrighted characters, logos
or artwork from games, films or anime. Themes can be *inspired by* a mood or genre, but every
asset is made from scratch.

---

## ❤️ Support the project

Kill Mode is free and always will be. If you'd like to help new themes arrive faster, you can
support it on Patreon:

### 👉 **[patreon.com/cw/PsychoKnight](https://www.patreon.com/cw/PsychoKnight)**

Supporters get early previews of upcoming themes and a say in which theme is built next.

Starring the repo and sharing screenshots helps too.

---

## 🙏 Credits

Kill Mode is made by **PsychoKnight**, with help from Claude (Anthropic) as a coding partner.

It stands on the shoulders of free tools and the people who make them: Lively Wallpaper,
Windhawk, Millennium and SpaceTheme, Vencord and the midnight theme, Open-Meteo, Python,
faster-whisper, LibreHardwareMonitor and more. The full list and their licences are in
**[CREDITS.md](CREDITS.md)**.

---

## 📜 Licence

Kill Mode's own code and art are released under the **[MIT licence](LICENSE)**. You can use,
change and share them, as long as the copyright notice stays.

Third-party tools keep their own licences ([CREDITS.md](CREDITS.md)). Kill Mode is not
affiliated with or endorsed by Microsoft, Lively, Windhawk, Opera, Valve, Discord or any game,
film or anime studio.

<div align="center">

**殺 · 静 · 眠**

</div>
