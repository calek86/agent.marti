# Agent Marti

A dark window. Tabs are a glass bar. Below it, the active tab's see-through console panes sit over the corridor portrait, which shows through the bar and every pane. The preview shows a split tab: a large console, a file listing below it, and a narrow right column running the optional `macstat.py` hardware view above its process table (see Optional: macstat panes).

![Agent Marti](preview.png)

## What you see

Two bands, top to bottom, with no system title bar.

1. **Tabs**, 48px. The current space's tabs, then `+`. The active tab has a red edge. A status dot uses the tab's most urgent agent. The bar is translucent, so the portrait shows through it.
2. **Stage**. The active tab's panes (one, or a Herdr split), with twelve pixels of the portrait around them. Each pane is a translucent dark frame (`#07090da6`, about 65% opaque), so the portrait shows through it. Terminals are fully transparent (`terminal_opacity` 0); the pane frame carries the glass. Theme surfaces (`background`, `chrome`, `surface`, `raised`, `hover`) use the same kind of alpha, so dialogs and popups that read those colors stay glass too. The active pane has a red edge. A pane header appears on hover.

Terminal text is JetBrains Mono 13. The accent is `#e24b3c` on the ink theme.

## How it behaves

- Click selects a tab. Dragging a tab onto another reorders them. A wheel or trackpad swipe on the bar moves to the next or previous tab.
- Double-click opens the shipped prompt, filled with the name the bar is showing. Saving runs `tab.rename`. An empty name gives the tab back to Herdr.
- `+` opens the shipped new-tab menu. The palette command New shell tab runs `tab.new` with no program.
- Right-click opens the shipped tab menu.
- Closing the active tab uses `tab.close` for that tab.
- The stage is `content: { tab: "active" }`. It shows the active tab's panes, including any splits made in Herdr; the layout itself does not build extra panes.
- Agent titles follow Herdr's own rule: a tab nobody named shows its agent's live title; a name a person saved stays.

## Built from

- **The layout** (`layouts/agent-marti.json`): a root column titled `Agent Marti`, `titlebar: "none"`, `traffic_lights: [18, 16]`, theme `ink`, and the portrait at `backgrounds/marti-corpo.png` with `fit: "cover"` on the root only. The stage has no background of its own, so one copy of the portrait runs unbroken behind the tab bar and the panes. The tab block is 48px, `window_drag: true`, background `#07090cb3`. The stage has padding 12. Root `terminal_opacity` is 0 so every terminal shows the pane frame behind its text. The pane frame has no corner radius, background `#07090da6`, and the shipped `pane` header on hover. `lone: true` frames a tab's lone pane with the same glass, and split panes get the same frame. Theme color overrides give `background`, `chrome`, `surface`, `raised`, and `hover` matching alpha.
- **One mod** (`mods/agent-marti/`), `place: "none"`, drawn where the layout sets `props.role` to `tabs`. It reads `spaces()`, `panes()`, `theme()`, `window()` and `settings()`.
- **Shipped parts:** `prompt` for rename, `new-menu` for the plus button, `menu` for the right-click, `pane` for the hover header.
- **Art:** `backgrounds/marti-corpo.png`, the same corridor portrait used behind the terminal. `layouts/agent-marti.svg` is the settings preview.

## Optional: macstat panes

`optional/macstat/macstat.py` is the hardware and process dashboard in the preview's right column. It is a manual add-on, not part of the layout: `install.sh` does not copy it, and neither the layout nor the mod starts it, so switching layouts never depends on it.

- **Needs:** macOS and Python 3.9 or newer, standard library only.
- **Install:** copy it anywhere you like, for example `mkdir -p ~/.config/herdr/dashboards && cp optional/macstat/macstat.py ~/.config/herdr/dashboards/`.
- **Run:** split a tab in Herdr and run `python3 ~/.config/herdr/dashboards/macstat.py hw` in one pane for system, weather, CPU, memory, disk, power, network, uptime and the Music player, and `python3 ~/.config/herdr/dashboards/macstat.py proc` in another for the top-process table.
- **What it touches:** it runs local programs (`sysctl`, `ioreg`, `osascript` for Music and similar), and the hw view reaches the network for weather (`wttr.in`) and the public IP (`api.ipify.org`, falling back to `ifconfig.me`). Location and network details start hidden behind its privacy toggle.

## Watch out

- Rounded pane corners are off on purpose. Herdr only cuts those corners over an opaque stage, and an opaque stage would hide the portrait around the pane.
- Put the portrait on the root only. A second `cover` background on the stage is scaled to the stage, not the window, so it sits 48px lower and larger than the root copy and the corridor and figure jump at the tab bar's bottom edge.
- The portrait path is in the Herdr app home, not inside the mod. `install.sh` copies it to `backgrounds/marti-corpo.png`. A missing file leaves a blank background.
- Do not install this over `~/.config/herdr`. That folder is the terminal multiplexer. This layout belongs in `~/.config/herdr-app`.
- `install.sh` will not replace a file that is already there unless `AGENT_MARTI_FORCE=1`.
- The layout name is `agent-marti`, with a hyphen. Herdr does not load `layouts/<name>.json` when `<name>` contains a dot, and `layout.switch` then stays on the previous layout while still returning ok. The git repo can keep the dotted name. The window title stays `Agent Marti`.
