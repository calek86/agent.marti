# Agent Marti

A dark desk window. Tabs are a glass bar. The corridor portrait shows behind the bar and between the panes. The active tab's own splits fill the rest of the window.

![Agent Marti](preview.png)

## What you see

Two bands, top to bottom, with no system title bar. macOS window buttons sit in the tab bar.

1. **Tabs**, 48px. The current space's tabs, then `+`. The active tab has a red edge. A status dot uses the tab's most urgent agent. The bar is translucent, so the portrait shows through it.
2. **Stage**. Twelve pixels of the portrait around the tab's panes, and ten pixels of it between them. Each pane is a translucent dark frame (`#07090da6`, about 65% opaque) so the portrait shows through every pane, including a tab with only one. Terminals are fully transparent (`terminal_opacity` 0); the pane frame carries the glass. Theme surfaces (`background`, `chrome`, `surface`, `raised`, `hover`) use the same kind of alpha, so dialogs and popups that read those colors stay glass too. The focused pane has a red border. A pane header appears on hover.

Terminal text is JetBrains Mono 14. The accent is `#e24b3c` on the ink theme.

## How it behaves

- Click selects a tab. Dragging a tab onto another reorders them. A wheel or trackpad swipe on the bar moves to the next or previous tab.
- Double-click opens the shipped prompt, filled with the name the bar is showing. Saving runs `tab.rename`. An empty name gives the tab back to Herdr.
- `+` opens the shipped new-tab menu. The palette command New shell tab runs `tab.new` with no program.
- Right-click opens the shipped tab menu.
- Closing the active tab uses `tab.close` for that tab.
- The stage is `content: { tab: "active" }`. Splits, zoom, and programs belong to the tab. This layout does not create the hardware or process panes.
- Agent titles follow Herdr's own rule: a tab nobody named shows its agent's live title; a name a person saved stays.

## Built from

- **The layout** (`layouts/agent-marti.json`): a root column titled `Agent Marti`, `titlebar: "none"`, `traffic_lights: [18, 16]`, theme `ink`, and the portrait at `backgrounds/marti-corpo.png` with `fit: "cover"` on the root and again on the stage. The tab block is 48px, `window_drag: true`, background `#07090cb3`. The stage has padding 12. Root `terminal_opacity` is 0 so every terminal shows the pane frame behind its text. Pane frames use a 10px gap, no corner radius, background `#07090da6`, and the shipped `pane` header on hover. `lone: true` frames a tab that has one pane too, with the same glass. Theme color overrides give `background`, `chrome`, `surface`, `raised`, and `hover` matching alpha.
- **One mod** (`mods/agent-marti/`), `place: "none"`, drawn where the layout sets `props.role` to `tabs`. It reads `spaces()`, `panes()`, `theme()`, `window()` and `settings()`.
- **Shipped parts:** `prompt` for rename, `new-menu` for the plus button, `menu` for the right-click, `pane` for the hover header.
- **Art:** `backgrounds/marti-corpo.png`, the same corridor portrait used behind the terminal. `layouts/agent-marti.svg` is the settings preview.

## Watch out

- Rounded pane corners are off on purpose. Herdr only cuts those corners over an opaque stage, and an opaque stage would hide the portrait in the gaps.
- The portrait path is in the Herdr app home, not inside the mod. `install.sh` copies it to `backgrounds/marti-corpo.png`. A missing file leaves a blank background.
- Do not install this over `~/.config/herdr`. That folder is the terminal multiplexer. This layout belongs in `~/.config/herdr-app`.
- `install.sh` will not replace a file that is already there unless `AGENT_MARTI_FORCE=1`.
- The layout name is `agent-marti`, with a hyphen. Herdr does not load `layouts/<name>.json` when `<name>` contains a dot, and `layout.switch` then stays on the previous layout while still returning ok. The git repo can keep the dotted name. The window title stays `Agent Marti`.
