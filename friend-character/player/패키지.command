#!/bin/bash
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
player_dir="$(cd "$(dirname "$0")" && pwd -P)"
character_dir="$(dirname "$player_dir")"
runtime_dir="$(dirname "$character_dir")/runtime"
app_name="Lavender Meadow.app"
zip_name="Lavender Meadow-macOS.zip"
executable=LavenderMeadow
binary=
icon=

usage() {
    cat <<'HELP'
사용법: ./패키지.command [--binary 실행파일] [--icon 아이콘.icns]
프로젝트 runtime 폴더에 Lavender Meadow.app과 Lavender Meadow-macOS.zip을 만듭니다.
--binary를 생략하면 현재 Mac의 소스를 Release 구성으로 빌드합니다.
HELP
}
fail() { printf '%s\n' "$*" >&2; exit 1; }
while (($#)); do
    case "$1" in
        --binary|--icon)
            (($# >= 2)) || fail "$1 다음에 파일 경로를 입력하세요."
            if [[ "$1" == --binary ]]; then binary="$2"; else icon="$2"; fi
            shift 2 ;;
        --help|-h) usage; exit 0 ;;
        *) usage >&2; fail "알 수 없는 옵션 $1" ;;
    esac
done
[[ "$(uname -s)" == Darwin ]] || fail "macOS에서 이 명령을 실행하세요."
[[ -n "$icon" || ! -f "$player_dir/assets/Meadow.icns" ]] || icon="$player_dir/assets/Meadow.icns"
[[ -z "$icon" || -f "$icon" ]] || fail "아이콘을 읽을 수 없습니다. $icon"

mkdir -p "$runtime_dir"
lock="$runtime_dir/.meadow-package.lock"
/usr/bin/shlock -p "$$" -f "$lock" || fail "다른 패키징 작업이 이 프로젝트를 사용 중입니다."
stage=
installed_app=0
cleanup() {
    local status=$?
    trap - EXIT
    if [[ -n "$stage" ]]; then
        if ((status != 0)); then
            if ((installed_app)); then mv "$runtime_dir/$app_name" "$stage/failed.app"; fi
            if [[ -e "$stage/previous.app" ]]; then mv "$stage/previous.app" "$runtime_dir/$app_name"; fi
        fi
        /bin/rm -rf -- "$stage"
    fi
    /bin/rm -f -- "$lock"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
stage="$(mktemp -d "$runtime_dir/.meadow-package.XXXXXXXX")"

if [[ -z "$binary" ]]; then
    project_id="$(printf '%s' "$player_dir" | cksum | cut -d ' ' -f 1)"
    build_dir="${XDG_CACHE_HOME:-$HOME/Library/Caches}/CharacterPlayer/$project_id"
    cmake -S "$player_dir" -B "$build_dir" -DCMAKE_BUILD_TYPE=Release
    cmake --build "$build_dir" --config Release --target character_player --parallel 4
    binary="$build_dir/character_player"
    [[ -x "$binary" ]] || binary="$build_dir/Release/character_player"
fi
[[ -f "$binary" && -x "$binary" ]] || fail "실행 파일을 읽을 수 없습니다. $binary"
contents="$stage/$app_name/Contents"
resources="$contents/Resources"
mkdir -p "$contents/MacOS" "$resources/Notices"
install -m 755 "$binary" "$contents/MacOS/$executable"
for directory in assets shaders; do
    /usr/bin/ditto --noextattr --norsrc "$player_dir/$directory" "$resources/$directory"
done
install -m 644 "$character_dir/Character.glb" "$resources/Character.glb"
install -m 644 "$player_dir/README.md" "$resources/사용 안내.md"
install -m 644 "$character_dir/사용 안내.md" "$resources/Notices/캐릭터와 모션 출처.md"
install -m 644 "$player_dir/vendor/lab4-source.tar.gz" "$resources/Notices/course-libraries.tar.gz"
if [[ -n "$icon" ]]; then
    install -m 644 "$icon" "$resources/Meadow.icns"
    # The source tree holds the bundle icon beside the art; Finder reads the
    # installed copy at the top of Resources.
    /bin/rm -f -- "$resources/assets/Meadow.icns"
fi
find "$resources" -type f -name '.DS_Store' -delete

cat > "$contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key><string>LavenderMeadow</string>
  <key>CFBundleDisplayName</key><string>Lavender Meadow</string>
  <key>CFBundleName</key><string>Lavender Meadow</string>
  <key>CFBundleIdentifier</key><string>ie.tcd.graphics.lavender-meadow</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST
if [[ -n "$icon" ]]; then
    /usr/bin/plutil -insert CFBundleIconFile -string Meadow.icns "$contents/Info.plist"
fi
/usr/bin/plutil -lint "$contents/Info.plist" >/dev/null
# A bundle moved to another Mac can resolve system frameworks and dylibs by
# their install names. Flag accidental links to this computer's build tree.
/usr/bin/otool -L "$contents/MacOS/$executable" > "$stage/linked.txt"
while IFS= read -r library; do
    case "$library" in
        /System/Library/*|/usr/lib/*) ;;
        *) fail "앱 외부의 동적 라이브러리가 필요합니다. $library" ;;
    esac
done < <(sed -En 's/^[[:space:]]+(.+) \(compatibility version .*/\1/p' "$stage/linked.txt")
/usr/bin/codesign --force --sign - --timestamp=none "$stage/$app_name"
/usr/bin/codesign --verify --strict "$stage/$app_name"
help_text="$("$contents/MacOS/$executable" --help)"
[[ "$help_text" == *--studio* && "$help_text" == *--demo* ]] || fail "초원과 스튜디오를 포함하는 실행 파일이 필요합니다."
/usr/bin/ditto -c -k --sequesterRsrc --keepParent "$stage/$app_name" "$stage/$zip_name"
/usr/bin/unzip -tqq "$stage/$zip_name"

# Stage on the destination volume so each file rename completes atomically.
# Keep the previous application until the staged archive has also been moved.
if [[ -e "$runtime_dir/$app_name" ]]; then mv "$runtime_dir/$app_name" "$stage/previous.app"; fi
mv "$stage/$app_name" "$runtime_dir/$app_name"
installed_app=1
mv -f "$stage/$zip_name" "$runtime_dir/$zip_name"
printf '%s\n' "$runtime_dir/$app_name" "$runtime_dir/$zip_name"
