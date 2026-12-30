#!/bin/sh
# Package the standalone Mach-O executable for local use on Apple Silicon.
set -eu

fail() { printf 'vela app: %s\n' "$*" >&2; exit 1; }
usage() {
    echo 'Usage: vela app FILE --name NAME --id IDENTIFIER -o PATH.app [--resource FILE]...'
    echo 'Build an ad hoc signed macOS app with optional files under Contents/Resources.'
}

case "${1-}" in
    --help|-h) usage; exit 0 ;;
    '') usage >&2; exit 1 ;;
esac
[ "$(uname -sm)" = "Darwin arm64" ] || fail "native Apple Silicon required"
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
source=$1
shift
[ -f "$source" ] || fail "expected an input file"
name=
identifier=
out=

options() {
    while [ "$#" -gt 0 ]; do
        [ "$#" -ge 2 ] && [ -n "$2" ] || fail "expected a value for $1"
        case "$1" in
            --name) [ -z "$name" ] || fail "duplicate --name"; name=$2 ;;
            --id) [ -z "$identifier" ] || fail "duplicate --id"; identifier=$2 ;;
            -o) [ -z "$out" ] || fail "duplicate -o"; out=$2 ;;
            --resource) [ -f "$2" ] && [ ! -L "$2" ] || fail "expected a regular resource file" ;;
            *) fail "unknown option $1" ;;
        esac
        shift 2
    done
}
options "$@"
case "$name" in ''|.|..|*/*|*:*|*[[:cntrl:]]*) fail "expected a valid app name" ;; esac
case "$identifier" in
    *[!A-Za-z0-9.-]*|.*|*.|*..*|*-.*|*.-*|-*|*-) fail "invalid bundle identifier" ;;
    *.*) ;;
    *) fail "use a reverse DNS identifier such as org.example.hello" ;;
esac
case "${out##*/}" in ?*.app) ;; *) fail "expected -o PATH.app" ;; esac
case "$out" in /*) ;; *) out=$PWD/$out ;; esac
[ ! -e "$out" ] && [ ! -L "$out" ] || fail "destination already exists"

# Build beside the final app so the signed Contents directory moves intact.
work=$(mktemp -d "${out%/*}/.vela-app.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM
app=$work/Package.app
contents=$app/Contents
mkdir -p "$contents/MacOS" "$contents/Resources"
while [ "$#" -gt 0 ]; do
    if [ "$1" = --resource ]; then
        target=$contents/Resources/${2##*/}
        [ ! -e "$target" ] || fail "duplicate resource ${2##*/}"
        cat < "$2" > "$target"
    fi
    shift 2
done
# Keep the signed executable's path stable across Unicode normalization
# by the filesystem and the bundle verifier. Display names stay intact.
executable=$name
case "$name" in
    *[!abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-]*) executable=VelaApp ;;
esac
"$root/vela" build "$source" --self-hosted -o "$contents/MacOS/$executable"

# Use Apple's property list writer so user text never becomes raw XML.
plist=$contents/Info.plist
plutil -create xml1 "$plist"
field() { plutil -insert "$1" -string "$2" "$plist"; }
field CFBundleName "$name"
field CFBundleDisplayName "$name"
field CFBundleExecutable "$executable"
field CFBundleIdentifier "$identifier"
field CFBundlePackageType APPL
field CFBundleInfoDictionaryVersion 6.0
field CFBundleShortVersionString 1.0
field CFBundleVersion 1
plutil -lint "$plist" >/dev/null
codesign --force --sign - --timestamp=none "$app"
codesign --verify --strict --verbose=4 "$app"

# Reserve the name only after signing. A concurrent creator must win.
mkdir "$out" || fail "could not create $out"
if ! mv "$contents" "$out/Contents"; then
    rmdir "$out"
    fail "could not publish $out"
fi
printf 'Built %s\n' "$out"
