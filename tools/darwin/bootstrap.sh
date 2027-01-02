#!/bin/sh
# Apple tool and filesystem adapter for main.vel. Only the first two
# links (seed and driver) need a frozen copy of the linker runtime.
set -eu
export LC_ALL=C
die() { echo "vela: $*" >&2; exit 1; }
[ "$(uname -sm)" = "Darwin arm64" ] || die "native Apple Silicon required"
here=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd -P)
root=$(CDPATH= cd -P -- "$here/../.." && pwd -P)
boot=$root/packages/vela/bootstrap
bin=$root/.build/darwin-arm64
seed=$boot/seed/darwin-arm64
action=$1
dest=${2-}
mkdir -p "$bin"
work=$(mktemp -d "$bin/prepare.XXXXXXXX")
trap 'rm -rf "$work"' EXIT

sdk_path=
# Match the object version to ld's deployment target, even on a newer SDK.
minimum=-mmacosx-version-min=${MACOSX_DEPLOYMENT_TARGET:-11.0}
assemble() { /usr/bin/as -arch arm64 "$minimum" -o "$2" "$1"; }
find_sdk() {
    if [ -z "$sdk_path" ]; then
        sdk_path=$(/usr/bin/xcrun --sdk macosx --show-sdk-path)
        sdk_version=$(/usr/bin/xcrun --sdk macosx --show-sdk-version)
    fi
}
link() {
    find_sdk
    output=$1
    shift
    /usr/bin/ld -arch arm64 -stack_size 0x2000000 \
        -platform_version macos "${MACOSX_DEPLOYMENT_TARGET:-11.0}" "$sdk_version" \
        -syslibroot "$sdk_path" "$@" -lSystem -o "$output"
}
# Compile the Metal bridge for --with-gpu and set "bridge" to a directory
# of objects. Its name covers everything that decides their contents, so a
# changed file never touches another build. One rename publishes the whole
# directory. If a concurrent build got there first, use its copy.
build_bridge() {
    find_sdk
    minimum=-mmacosx-version-min=${MACOSX_DEPLOYMENT_TARGET:-11.0}
    set -- -arch arm64 -O2 -fobjc-arc -Wall -Wextra "$minimum" -isysroot "$sdk_path"
    # Compile in the failure hooks used by the tests. This cannot request
    # GPU support, because only --with-gpu ever reaches this function.
    if [ "${VELA_GPU_TEST-}" = 1 ]; then set -- "$@" -DVELA_GPU_TEST; fi
    (
        cd "$here/gpu" &&
            shasum -a 256 bridge.m batch.m stream.m encode.m device.m trace.m memory.m buffers.m ./*.h &&
            printf '%s\n' "$@" "$sdk_version" &&
            /usr/bin/clang --version
    ) > "$work/bridge.inputs" || die "incomplete Metal bridge in $here/gpu"
    sum=$(shasum -a 256 < "$work/bridge.inputs")
    bridge=$bin/bridge-${sum%% *}
    if [ -d "$bridge" ]; then return; fi
    mkdir "$work/bridge"
    jobs=
    for name in bridge batch stream encode device trace memory buffers; do
        /usr/bin/clang "$@" -c "$here/gpu/$name.m" -o "$work/bridge/$name.o" &
        jobs="$jobs $!"
    done
    failed=no
    for job in $jobs; do wait "$job" || failed=yes; done
    [ "$failed" = no ] || die "could not compile the Metal bridge"
    "$dest/vela-host" "$work/bridge" "$bridge" || [ -d "$bridge" ] || die "could not store the Metal bridge"
}
# Link the user program outside the cache lock, using the pinned driver.
if [ "$action" = link ]; then
    driver=$dest/vela-darwin
    mode=scalar
    if [ -f "$here/utf8.s" ]; then mode=vector; fi
    "$driver" render "$root" hosted "$mode" > "$work/app.s"
    (
        set --
        for file in "$here"/native/*.s "$root"/packages/vela-json/src/arm64/*.s; do
            if [ -f "$file" ]; then set -- "$@" "$file"; fi
        done
        "$driver" program "$dest/program.s" "$mode" "$@"
    ) >> "$work/app.s"
    if [ "${3-}" = --gpu ]; then
        build_bridge
        # The bridge checks the system version with @available, which needs
        # Clang's own runtime library. Let Clang name it.
        printf '.set VELA_HOSTED, 1\n.set VELA_GPU, 1\n' > "$work/abi.s"
        cat "$here/abi.s" >> "$work/abi.s"
        assemble "$work/abi.s" "$work/abi.o"
        assemble "$work/app.s" "$work/app.o"
        assemble "$dest/gpu.s" "$work/gpu.o"
        /usr/bin/clang -arch arm64 "$minimum" -isysroot "$sdk_path" -Wl,-stack_size,0x2000000 \
            "$work/app.o" "$work/abi.o" "$work/gpu.o" "$bridge"/*.o \
            -framework Metal -framework Foundation -o "$dest/program"
        exit 0
    fi
    # No Linux self-branch placeholder can ever be resolved by ld64.
    if grep -Eq '^vx_(sql_[0-9_]+|native_[A-Za-z0-9_]+):' "$dest/program.s"; then
        die "unresolved native adapter in the Darwin listing"
    fi
    package=${3-}
    manifest=${4-}
    output=${5-}
    set --
    # SQLite calls use the same local arena helpers with and without UI.
    if grep -qx 'bl vx_sql' "$dest/program.s"; then
        cat "$here/sqlite.s" >> "$work/app.s"
        set -- -lsqlite3
    fi
    case "$package" in
        --darwin-native|--darwin-native-ui)
            [ -f "$here/adapter.sh" ] || die "custom adapters need the --with-native distribution"
            . "$here/adapter.sh" ;;
    esac
    case "$package" in
        --package-ui|--darwin-native-ui)
            adapter=$root/packages/vela-ui/native
            [ -f "$adapter/Package.s" ] || die "missing Vela UI checkout, run git submodule update --init packages/vela-ui"
            # AppKit owns the main thread. Keep the collector on the Vela stack.
            sed -e 's/^\.globl _main$/.globl _VUIRuntimeMain/' -e 's/^_main:$/_VUIRuntimeMain:/' "$work/app.s" > "$work/ui.s"
            cat "$work/ui.s" "$adapter/Package.s" > "$work/app.s"
            vt=$adapter/vendor/libvterm
            # The UI bridge owns temporary C strings with free(), while
            # application adapters use reference-counted strings from vela.h.
            set -- "$@" -O2 -fobjc-arc -fmodules -DVELA_PACKAGE_UI \
                -Dvx_ok=VUIPrivateOK -Dvx_error=VUIPrivateError \
                -I"$vt/include" -I"$vt/src" "$vt"/src/*.c -framework ImageIO -lz \
                -I"$root/packages/vela/src" "$adapter"/*.m \
                -framework Carbon -framework Security -framework UserNotifications \
                -framework Metal -framework AppKit -framework QuartzCore ;;
    esac
    printf '.set VELA_HOSTED, 1\n' > "$work/abi.s"
    cat "$here/abi.s" >> "$work/abi.s"
    assemble "$work/abi.s" "$work/abi.o"
    assemble "$work/app.s" "$work/app.o"
    case "$package" in
        --package-ui|--darwin-native|--darwin-native-ui)
            find_sdk
            /usr/bin/clang -arch arm64 "$minimum" -isysroot "$sdk_path" \
                -Wl,-stack_size,0x2000000 "$work/app.o" "$work/abi.o" "$@" -o "$dest/program" ;;
        *) link "$dest/program" "$work/app.o" "$work/abi.o" "$@" ;;
    esac
    exit 0
fi

# The bootstrap always uses the macosx SDK selected by xcrun. Python on
# macOS can supply an SDKROOT that the caller's shell left unset. Use the
# same resolved SDK for assembly, linking and the toolchain fingerprint.
find_sdk
export SDKROOT="$sdk_path"
# Acquire the same BSD advisory lock as the benchmark readers. Create
# the first lock helper privately so simultaneous first builds are safe.
host=$bin/vela-host
build_host() {
    assemble "$here/host.s" "$work/host.o"
    link "$work/host" "$work/host.o"
}
if [ ! -x "$host" ]; then
    build_host
    host=$work/host
fi
exec 9>>"$bin/lock"
"$host" || die "could not lock the Apple Silicon toolchain"

# Include relative names as well as contents. Optional source directories
# may be absent from a checkout used only for the core compiler.
fingerprint() (
    cd "$root"
    set -- tools/darwin/main.vel tools/darwin/assembly.vel tools/darwin/bootstrap.sh \
        tools/darwin/abi.s tools/darwin/host.s tools/darwin/services.s \
        packages/vela/src/hostsys_darwin.s packages/vela/bootstrap/core/*.s \
        packages/vela/bootstrap/seed/darwin-arm64/SHA256SUMS \
        packages/vela/bootstrap/seed/darwin-arm64/vela-core.s.gz \
        packages/vela/bootstrap/seed/darwin-arm64/runtime.s.gz
    for file in tools/darwin/utf8.s tools/darwin/sqlite.s packages/vela/bootstrap/*.vel \
            packages/vela/bootstrap/core/*.vel packages/vela/bootstrap/reference/*.vel \
            packages/vela/bootstrap/wasm/*.vel packages/vela/bootstrap/recovery/*.vel \
            packages/vela/bootstrap/explain/*.vel; do
        if [ -f "$file" ]; then set -- "$@" "$file"; fi
    done
    shasum -a 256 "$@" > "$work/inputs" || exit 1
    printf '%s\0' "${MACOSX_DEPLOYMENT_TARGET-}" "$sdk_path" "$sdk_version" "${DEVELOPER_DIR-}" >> "$work/inputs"
    sum=$(shasum -a 256 < "$work/inputs") || exit 1
    printf '%s' "${sum%% *}"
)
stamp=$(fingerprint)
# The planner for --with-gpu adds its own files to the common stamp.
# Editing one rebuilds that tool alone, and only for a flagged build.
planner_stamp() {
    sum=$(cd "$boot/gpu" && shasum -a 256 ./*.vel | shasum -a 256) || exit 1
    printf '%s' "$stamp-${sum%% *}"
}
gpu_stamp=
if [ "${5-}" = gpu ]; then gpu_stamp=$(planner_stamp); fi
available=:
if [ "$action" != rebuild ] && [ "$action" != reference ] &&
    [ -x "$bin/vela-host" ] && [ -x "$bin/vela-core" ] && [ -x "$bin/vela-bundle" ] &&
    [ -x "$bin/vela-optimize" ] && [ -x "$bin/vela-darwin" ] &&
    [ -f "$bin/ready" ] && [ "$(cat "$bin/ready")" = "$stamp" ]; then
    available=:core:
    for name in reference wasm recover explain manifest; do
        [ -f "$bin/$name.ready" ] && [ "$(cat "$bin/$name.ready")" = "$stamp" ] || continue
        if [ "$name" = reference ]; then
            [ -x "$bin/vela-reference0" ] && [ -x "$bin/vela-reference1" ] && [ -x "$bin/vela-reference2" ] || continue
        else
            [ -x "$bin/vela-$name" ] || continue
        fi
        available=$available$name:
    done
    if [ -n "$gpu_stamp" ] && [ -x "$bin/vela-gpu" ] && [ -f "$bin/gpu.ready" ] &&
        [ "$(cat "$bin/gpu.ready")" = "$gpu_stamp" ]; then
        available=${available}gpu:
    fi
fi

link_tool() {
    if [ ! -f "$work/abi.o" ]; then assemble "$here/abi.s" "$work/abi.o"; fi
    if [ ! -f "$work/$2.runtime" ]; then
        "$driver" render "$root" "$2" scalar > "$work/$2.runtime"
    fi
    cat "$work/$2.runtime" "$work/$1.s" > "$work/tool.s"
    assemble "$work/tool.s" "$work/tool.o"
    link "$work/$1" "$work/tool.o" "$work/abi.o"
}

if [ "$available" = : ]; then
    (cd "$seed" && shasum -a 256 vela-core.s.gz runtime.s.gz) > "$work/check"
    cmp -s "$work/check" "$seed/SHA256SUMS" || die "Darwin assembly seed checksum mismatch"
    if [ ! -x "$work/host" ]; then build_host; fi
    gzip -dc "$seed/runtime.s.gz" > "$work/frozen.runtime"
    gzip -dc "$seed/vela-core.s.gz" > "$work/seed.s"
    link_tool seed frozen
    "$work/seed" --darwin "$here/main.vel" "$here/assembly.vel" > "$work/start.s"
    link_tool start frozen
    driver=$work/start
else
    driver=$bin/vela-darwin
fi

# Consume one source per line. Only the reference module set is a glob.
# Paths from the user or a checkout with spaces never enter the plan.
compile() (
    cd "$boot"
    compiler=$work/$1
    if [ "$1" = installed ]; then compiler=$bin/vela-core; fi
    "$driver" sources "$2" > "$work/sources"
    target=$work/$3.s
    if [ "$2" = reference ]; then set -- --tool; else set --; fi
    while IFS= read -r source; do
        if [ "$source" = '*.vel' ]; then set -- "$@" ./*.vel
        else set -- "$@" "$source"; fi
    done < "$work/sources"
    "$compiler" --darwin "$@" > "$target"
)
"$driver" plan "$action" "${3-}" "${4-}" "${5-}" "$available" > "$work/plan"
while read -r op a b c; do
    case "$op" in
        compile) compile "$a" "$b" "$c" ;;
        link) link_tool "$a" "$b" ;;
        compare) cmp -s "$work/$a.s" "$work/$b.s" || die "$b did not reproduce its assembly" ;;
        verify)
            [ "$(fingerprint)" = "$stamp" ] || die "compiler sources changed during bootstrap, retry"
            [ -z "$gpu_stamp" ] || [ "$(planner_stamp)" = "$gpu_stamp" ] ||
                die "planner sources changed during bootstrap, retry" ;;
        install)
            case "$b" in
                core|bundle|optimize|darwin) ready=ready ;;
                reference[012]) ready=reference.ready ;;
                *) ready=$b.ready ;;
            esac
            rm -f "$bin/$ready"
            if [ "$b" = core ]; then
                "$host" "$work/host" "$bin/vela-host"
                host=$bin/vela-host
            fi
            "$host" "$work/$a" "$bin/vela-$b" ;;
        ready)
            if [ "$a" = gpu ]; then printf '%s' "$gpu_stamp" > "$work/stamp"
            else printf '%s' "$stamp" > "$work/stamp"; fi
            "$host" "$work/stamp" "$bin/$ready"
            case "$a" in
                core) echo "Verified three identical generations of Vela compiler, loader, optimizer and Darwin driver assembly" >&2 ;;
                reference) echo "Verified three identical generations of Vela reference assembly" >&2 ;;
            esac ;;
        pin) ln "$bin/vela-$a" "$dest/vela-$b" ;;
        *) die "unknown build operation" ;;
    esac
done < "$work/plan"
