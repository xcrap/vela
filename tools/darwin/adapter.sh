# Sourced by bootstrap.sh only for a trusted --native manifest. Preserve
# earlier link arguments (e.g. SQLite). Never evaluate a manifest as shell.
case "$manifest" in
    /*.link) ;;
    *.link) manifest=$PWD/$manifest ;;
    *) die "expected a trusted .link manifest" ;;
esac
[ -f "$manifest" ] && [ ! -L "$manifest" ] || die "expected a regular .link file"
if [ -n "$output" ] && [ "$output" -ef "$manifest" ]; then die "output conflicts with manifest"; fi
"$dest/vela-manifest" "$manifest" --darwin > "$work/manifest"
find_sdk
target_version=
native_path() {
    case "$1" in
        /*) path=$1 ;;
        *) path=${manifest%/*}/$1 ;;
    esac
}

# Validate all inputs and collect global settings before compiling any
# source. Absolute paths keep leading '-' and '@' out of clang's options.
while IFS= read -r directive; do
    value=${directive#* }
    case "${directive%% *}" in
        input)
            native_path "$value"
            [ -f "$path" ] || die "expected a file: $path"
            if [ -n "$output" ] && [ "$output" -ef "$path" ]; then die "output conflicts with a native input"; fi
            case "$path" in
                *.c|*.m|*.o|*.a|*.dylib) ;;
                *) die "expected C, Objective-C, object, static archive or dylib: $path" ;;
            esac ;;
        include)
            native_path "$value"
            [ -d "$path" ] || die "expected an include directory: $path" ;;
        macos-min)
            [ -z "$target_version" ] || die "duplicate macos-min"
            target_version=$value ;;
        framework|library) ;;
        *) die "unexpected native directive" ;;
    esac
done < "$work/manifest"
minimum=-mmacosx-version-min=${target_version:-${MACOSX_DEPLOYMENT_TARGET:-11.0}}

# Compile app adapters separately so their headers, ARC settings and
# runtime helpers stay independent from the checked AppKit package.
compile_adapters() {
    set -- -arch arm64 -O2 "$minimum" -isysroot "$sdk_path" -I"$root/packages/vela/src"
    /usr/bin/clang "$@" -c "$here/adapter.c" -o "$work/adapter.o"
    while IFS= read -r directive; do
        if [ "${directive%% *}" = include ]; then
            native_path "${directive#* }"
            set -- "$@" -I "$path"
        fi
    done < "$work/manifest"
    index=0
    while IFS= read -r directive; do
        case "$directive" in
            'input '*.c|'input '*.m)
                native_path "${directive#* }"
                index=$((index + 1))
                arc=
                case "$path" in *.m) arc=-fobjc-arc ;; esac
                /usr/bin/clang "$@" ${arc:+"$arc"} -c "$path" -o "$work/native-$index.o" ;;
        esac
    done < "$work/manifest"
}
compile_adapters
set -- "$@" "$work/adapter.o"
index=0
while IFS= read -r directive; do
    value=${directive#* }
    case "$directive" in
        'input '*.c|'input '*.m)
            index=$((index + 1))
            set -- "$@" "$work/native-$index.o" ;;
        'input '*) native_path "$value"; set -- "$@" "$path" ;;
        'framework '*) set -- "$@" -framework "$value" ;;
        'library '*) set -- "$@" "-l$value" ;;
    esac
done < "$work/manifest"

# Only the Vela thread may copy a transferred C result into the arena.
cat >> "$work/app.s" <<'ASM'
.text
.p2align 2
.globl _vx_darwin_copy
.private_extern _vx_darwin_copy
_vx_darwin_copy:
    mov x2, x1
    mov x1, x0
    b .Kstring
ASM
