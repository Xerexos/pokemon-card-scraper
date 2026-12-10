#!/bin/bash
# Double-click to start Card Bot. Keep this window open; close it to stop Card Bot.
cd "$(dirname "$0")" || exit 1
# macOS marks downloaded files as "from the internet". You already allowed this file,
# so clear that mark on the rest of the Card Bot folder too, then start.
xattr -dr com.apple.quarantine . 2>/dev/null
chmod +x ./CardBot 2>/dev/null
exec ./CardBot "$@"
