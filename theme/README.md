# Kill Mode theme pack - Mugen (optional)

Everything here stays in your Kill Mode folder, under `theme\`. Two parts are automatic, and four are one-time
steps inside each app.

| Part | How | Survives a Windows reinstall? |
|---|---|---|
| Windows colours, cursors, sounds, lock screen, desktop picture, hidden icons/taskbar | `setup\3_apply_theme.bat` | Files yes. Rerun the script to re-link them. |
| Taskbar, Start menu, notifications, File Explorer | Windhawk **portable** in `apps\Windhawk` | Yes. Settings live in that folder. |
| Opera GX | GX Mod in `theme\operagx\KillModeGX` | Yes if Opera GX is installed in the Kill Mode folder (see below). |
| Steam | Millennium + SpaceTheme + Kill Mode colours | Yes if Steam is installed outside C:. |
| Discord | Vencord + `theme\discord\killmode.theme.css` | No. Discord always installs to C. Reinstall Vencord (2 minutes). |

Palette (v2.1: dark mode with blood-red accents; the wallpaper keeps its own glowing reds):

| Name | Colour | Used for |
|---|---|---|
| void | `#080808` | backgrounds |
| panel | `#0F0F0F` | panels and menus |
| red | `#A30000` | blood-red accent |
| ember | `#C00000` | highlights |
| dim | `#4A0A0A` | borders |
| bone | `#E8D8D0` | key text |

---|---|---|
| void | `#080000` | backgrounds |
| panel | `#100808` | panels and menus |
| red | `#CC1111` | main colour |
| ember | `#FF2222` | highlights |
| dim | `#6A2020` | borders |
| bone | `#E8D8D0` | key text |

---

## 1. Windows itself (automatic)

Double-click **`setup\3_apply_theme.bat`** and approve the admin prompt.

**What it changes:**
- dark mode, with the red accent on title bars
- red/black cursors and sci-fi system sounds
- desktop picture, lock screen and sign-in picture
- hides desktop icons and sets the taskbar to auto-hide

**What to expect:**
- Explorer restarts once, so the screen flickers.
- Your previous settings are saved first. **`setup\3_apply_theme.bat -Restore`** puts them all back.

**Skipping a part:** add any of these when running it: `-NoCursors`, `-NoSounds`,
`-NoLockScreen`, `-KeepIcons`, `-KeepTaskbar`.

**Lock screen:** if the lock screen doesn't change (some Windows editions ignore the setting the
script uses), set it by hand: Settings → Personalization → Lock screen → Picture →
`theme\images\lockscreen.jpg`.

---

## 2. Windhawk, portable (taskbar, Start menu, notifications, Explorer)

1. Download Windhawk from **windhawk.net** and keep the installer in `KillMode\installers\`.
2. Run it and choose **Portable**, with the folder **`KillMode\apps\Windhawk`**.
   Everything Windhawk does, including your mod settings, then stays in that folder.
3. Run `START_HERE.bat` again (or `setup\2_install_tasks.bat`). It sees Windhawk and adds it to startup.
4. In Windhawk, click **Explore**, then install these mods:
   - **Windows 11 Taskbar Styler**
   - **Windows 11 Start Menu Styler**
   - **Windows 11 Notification Center Styler**
   - **Windows 11 File Explorer Styler**
   - **Dark mode context menus** (makes all old-style right-click menus dark)
5. For each styler, open **Settings**, switch to **Textual mode**, select everything, and replace it
   with the matching file:

| Mod | Paste this file |
|---|---|
| Taskbar Styler | `theme\windhawk\taskbar-styler.yaml` |
| Start Menu Styler | `theme\windhawk\start-menu-styler.template.yaml` (v2.0: no picture, so the template is ready to paste as-is) |
| Notification Center Styler | `theme\windhawk\notification-center-styler.yaml` |
| File Explorer Styler | `theme\windhawk\file-explorer-styler.yaml` |

6. Click **Save**.

**The taskbar (v2.0):** themed dark red-black and set to **auto-hide**. Push the mouse to the
bottom edge and it slides up, tray icons included (Lively, Proton VPN, volume). Nothing on the
wallpaper sits underneath it any more.
- **Want it gone completely?** Click the **TASKBAR** button next to PASSIVE / KILL / SLEEP. That
  locks it away on both screens, and clicking again brings it back.
- **Updating from v1.x?** Paste the new Taskbar Styler and Start Menu Styler files again. The old
  taskbar file made the taskbar invisible.
- **Lively's window without the tray:** SYS → LIVELY.

**Why the cursors and Windows colours aren't Windhawk:** the classic Windows parts (old Control
Panel, dialog boxes) can also take a full custom red theme through a `.msstyles` file. That's a
binary file that needs a dedicated editor (msstyleEditor). I didn't make one: dark mode, the red
accent and the dark-menus mod cover most of the same ground without the login-loop risk custom
`.msstyles` themes carry. It can be a later add-on if you want it.

---

## 3. Opera GX

**Portable install (recommended):** when you install or reinstall Opera GX, click **Options** in its
installer and set the install path to `KillMode\apps\OperaGX`. Opera's installer also has a
standalone/USB option, which keeps the browser profile in that folder as well, so bookmarks and
logins survive a Windows reinstall.

**Load the mod:**
1. Open `opera://extensions` and turn on **Developer mode** (top right).
2. Click **Load unpacked** and pick the folder `KillMode\theme\operagx\KillModeGX`.
3. Open the GX Mods panel (sidebar). **Kill Mode** is listed.

**Updating the mod (v1.2):** in `opera://extensions`, click the **reload** arrow on the Kill Mode
card (or Remove it and Load unpacked again). Then in GX → Mods, switch to another theme and back
to Kill Mode so the new colours take.

**What the mod includes** (each part can be switched on or off in GX → Mods → Kill Mode):
- the theme colours: black background, blood red `#A30000` accents
- the eye wallpaper
- quiet, low click, tab and typing sounds (no hover sound). Still too loud? Turn the sound part
  of the mod off, or lower it with GX's own sound volume in the Mods panel.
- the **Kill Mode - Red Line** page shader, which you pick under Shaders
- red text selection and scrollbars on every website

---

## 4. Steam (Millennium + SpaceTheme)

1. Install **Millennium** from steambrew.app. It patches Steam in Steam's own folder, so if Steam
   lives outside C:, it survives a Windows reinstall.
2. In Steam, go to **Settings → Millennium → Themes**, find **SpaceTheme**, install it and apply it.
   SpaceTheme is MIT licensed.
3. Set the colours. SpaceTheme's colour settings in Millennium are the easy way. Enter the values
   from `theme\steam\killmode_root.css` (for example accent `204, 17, 17`, background `8, 0, 0`).
   If you'd rather copy a file, that file's header says where it goes.

---

## 5. Discord (Vencord)

You already accepted that client mods are against Discord's terms.

1. Install **Vencord** from vencord.dev. Keep the installer in `KillMode\installers\`.
2. In Discord, go to **Settings → Vencord → Themes → Open Themes Folder**.
3. Copy **`theme\discord\killmode.theme.css`** into that folder, then turn it on in the Themes tab.

**How the theme is built:** it uses the open-source *midnight* theme (MIT) for its layout, loaded
online, with the Kill Mode colours on top.

**After a Windows reinstall:** reinstall Discord, run the Vencord installer from `installers\`,
then repeat step 3.

---

## Rebuilding the assets

**Cursors and sounds** are generated by `tools\build_theme_assets.py`. Edit it and rerun:
```
runtime\python\python.exe tools\build_theme_assets.py
```

**Images** (`theme\images`, the GX wallpaper and icon) are renders of the wallpaper itself. To make
new ones, open this in Chrome and screenshot it:
```
wallpaper\index.html?demo=1&clean=1&role=main&mode=kill
```


## Lock screen and sign-in screen: can they be animated?

Not directly. Windows only allows a **still picture** on the lock screen and the sign-in screen
(`3_apply_theme` sets `theme\images\lockscreen.jpg`). Nothing supported can put live video or a
web page there.

The closest thing is to **let Lively be the screensaver**. After your chosen idle time, the
animated Kill Mode scene fills the screen. Touch the mouse and you drop to the (still) lock
screen:
1. Lively → Settings → find the **Screensaver** option, turn it on and pick the wait time.
2. If you want a password on wake, Windows' own screen saver settings have **"On resume, display
   logon screen"**.
