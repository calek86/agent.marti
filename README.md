# Agent Marti

![Agent Marti layout preview with the macstat hardware and process panes](preview.png)

A see-through Herdr window over a corridor portrait.

Tabs sit in a glass bar across the top. The console pane is semi-transparent, so the portrait shows through it: the pane frame is about 65% opaque and `terminal_opacity` is 0. The active tab and the active pane get a red edge. Terminal text stays dark enough to read.

This is a layout for the [Herdr app](https://herdr.dev). It does not change the terminal multiplexer in `~/.config/herdr`.

## Install

You need the [Herdr desktop app](https://herdr.dev) and `git`. The app command is `herdr-app`. If a shell says `command not found`, install the app and open a new terminal:

```sh
curl -fsSL https://releases.herdr.dev/app/install.sh | sh
```

That installs `herdr-app` into `~/.local/bin`. It does not replace a `herdr` terminal multiplexer you already have.

```sh
git clone https://github.com/calek86/agent.marti.git
cd agent.marti
./install.sh
herdr-app do layout.switch --name agent-marti
```

The layout file is `agent-marti`. Herdr skips a layout whose name contains a dot, so `agent.marti` never becomes the window. The title on the window is still Agent Marti.

`install.sh` copies the layout, the tab mod, and the portrait into `~/.config/herdr-app`. It leaves anything already there alone. `AGENT_MARTI_FORCE=1 ./install.sh` replaces those four paths. Open Herdr before the switch command. With no window, `herdr-app do` reports that it cannot find one.

From inside Herdr, an agent can do the same job after reading `~/.config/herdr-app/AGENTS.md`.

Switch windows later with `ctrl-shift-l`. Your other layouts stay where they are.

## Back to the default

Show Herdr's own window again:

```sh
herdr-app do layout.switch --name main
```

`ctrl-shift-l` still cycles through Agent Marti until the copied files are removed. This takes the skin out of the app and leaves every other layout alone:

```sh
rm -rf ~/.config/herdr-app/layouts/agent-marti.json \
       ~/.config/herdr-app/layouts/agent-marti.svg \
       ~/.config/herdr-app/mods/agent-marti \
       ~/.config/herdr-app/backgrounds/marti-corpo.png
```

Neither command touches `~/.config/herdr`. The files in this repo stay, so `./install.sh` puts the skin back.

## Tabs

- Click a tab to show it. Drag one onto another to reorder.
- Double-click a tab to name it. The name you type stays. Clear the field to let Herdr name it again.
- `+` opens Herdr's new-tab menu, so you pick the program first.
- The command palette entry **New shell tab** opens a shell tab in the current space.
- A dot on a tab is the most urgent agent in it: gold while working, red when it needs you, green when it finished out of view.
- A wheel or a sideways swipe on the bar moves between tabs.

## The pane

Herdr supports splits, and the skin frames whatever panes a tab has. The preview shows a split tab: a large console pane, a file listing below it, and a narrow column on the right running the `macstat.py` hardware view (system, weather, CPU, memory, disk, power, network and uptime) above its process table. `macstat.py` is an optional add-on in `optional/macstat/`, not installed by `install.sh`; `RECIPE.md` has the copy and run steps. Every pane is a semi-transparent console over the portrait, with a red edge on the pane that has the keyboard. Hover the top of the pane for Herdr's pane header.

`RECIPE.md` is the brief another agent can rebuild the window from.
