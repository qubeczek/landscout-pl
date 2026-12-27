#!/usr/bin/env bash
# Uruchamia polecenie strony (i wszystkie jej procesy potomne, także Claude Code) w izolacji bwrap.
# Widoczne: system tylko do odczytu, ten projekt (zapis wyłącznie w danych), konfiguracja Claude, Node.
# Niewidoczne: ~/.ssh, ~/.config, inne projekty, gniazdo Dockera, sesja systemd użytkownika, cudze procesy.
# Nie zastępować opcjami ProtectHome/InaccessiblePaths w jednostce systemd: usługa użytkownika ich tu po cichu NIE stosuje.
set -euo pipefail
P="$(cd "$(dirname "$0")/.." && pwd)"
C="$HOME/.claude"
HIST="$C/projects/$(printf '%s' "$P" | tr -c 'A-Za-z0-9' '-')"
mkdir -p "$HIST" "$P/scripts/.fb_profile" "$P/scripts/.cache" "$P/scripts/__pycache__"
args=(
  --die-with-parent --new-session --unshare-pid --unshare-ipc
  --ro-bind / / --dev /dev --proc /proc
  --tmpfs /tmp --tmpfs /var/tmp --tmpfs /dev/shm
  --tmpfs /run --ro-bind /run/systemd/resolve /run/systemd/resolve
  --tmpfs "$HOME"
  --ro-bind "$HOME/.local/bin" "$HOME/.local/bin"
  --ro-bind "$HOME/.local/share/claude" "$HOME/.local/share/claude"
  --ro-bind "$HOME/.local/share/node" "$HOME/.local/share/node"
  --ro-bind-try "$HOME/.cache/ms-playwright" "$HOME/.cache/ms-playwright"
  --bind "$C" "$C" --tmpfs "$C/projects" --bind "$HIST" "$HIST"
  --bind "$HOME/.claude.json" "$HOME/.claude.json"
  --ro-bind "$P" "$P"
  --bind "$P/properties" "$P/properties"
  --bind "$P/scripts/.fb_profile" "$P/scripts/.fb_profile"
  --bind "$P/scripts/.cache" "$P/scripts/.cache"
  --bind "$P/scripts/__pycache__" "$P/scripts/__pycache__"
)
# Ustawienia i rozszerzenia Claude oraz stan innych sesji: tylko odczyt albo ukryte.
for f in settings.json settings.local.json CLAUDE.md; do args+=(--ro-bind-try "$C/$f" "$C/$f"); done
for d in plugins skills agents commands hooks; do args+=(--ro-bind-try "$C/$d" "$C/$d"); done
for d in daemon jobs remote sessions uploads file-history paste-cache state backups rm-guard; do
  [ -d "$C/$d" ] && args+=(--tmpfs "$C/$d")
done
exec bwrap "${args[@]}" --chdir "$P/site" "$@"
