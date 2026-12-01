#!/bin/sh
# Copy Agent Marti into a Herdr app home. Existing files stay unless
# AGENT_MARTI_FORCE=1. This does not touch the terminal multiplexer
# config in ~/.config/herdr, and it does not switch the open window.
set -eu
SRC=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
DEST=${HERDR_APP_HOME:-"$HOME/.config/herdr-app"}
FORCE=${AGENT_MARTI_FORCE:-0}

install_one() {
  src=$1
  dest=$2
  if [ -e "$dest" ] && [ "$FORCE" != "1" ]; then
    echo "left in place: $dest"
    return
  fi
  mkdir -p "$(dirname "$dest")"
  rm -rf "$dest"
  cp -R "$src" "$dest"
  echo "installed: $dest"
}

mkdir -p "$DEST/layouts" "$DEST/mods" "$DEST/backgrounds"
install_one "$SRC/layouts/agent-marti.json" "$DEST/layouts/agent-marti.json"
install_one "$SRC/layouts/agent-marti.svg" "$DEST/layouts/agent-marti.svg"
install_one "$SRC/mods/agent-marti" "$DEST/mods/agent-marti"
install_one "$SRC/backgrounds/marti-corpo.png" "$DEST/backgrounds/marti-corpo.png"

# The first publish used a dotted name. Herdr never loads those files:
# a dot is how a mod command is spelled (mod.command).
for old in \
  "$DEST/layouts/agent.marti.json" \
  "$DEST/layouts/agent.marti.svg" \
  "$DEST/mods/agent.marti"
do
  if [ -e "$old" ]; then
    rm -rf "$old"
    echo "removed unused: $old"
  fi
done

echo
if ! command -v herdr-app >/dev/null 2>&1; then
  echo "herdr-app is not on PATH. Install the Herdr desktop app, then open a new terminal:"
  echo "  curl -fsSL https://releases.herdr.dev/app/install.sh | sh"
  echo "That adds herdr-app. It does not replace the herdr terminal multiplexer."
  echo
fi
echo "Open Herdr, then switch to this window:"
echo "  herdr-app do layout.switch --name agent-marti"
echo "Or ask the agent in Herdr:"
echo "  Read ~/.config/herdr-app/AGENTS.md, then switch to the layout agent-marti"
