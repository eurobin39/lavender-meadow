#!/bin/bash
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
player_dir="$(cd "$(dirname "$0")" && pwd -P)"
# CMake caches absolute paths. A moved or renamed project gets its own local build.
project_id="$(printf '%s' "$player_dir" | cksum | cut -d ' ' -f 1)"
build_dir="${XDG_CACHE_HOME:-$HOME/Library/Caches}/CharacterPlayer/$project_id"
cmake -S "$player_dir" -B "$build_dir" -DCMAKE_BUILD_TYPE=Release >&2
cmake --build "$build_dir" --config Release --parallel 4 >&2
exec "$build_dir/character_player" "$@"
