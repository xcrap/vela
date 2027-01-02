#!/bin/sh
# Select the standalone compiler before looking for Rust or its build cache.
# A failed standalone check or build never retries with a different compiler.
core_dir=$root/packages/vela/bootstrap/core
system=$(uname -s)
# Follow only imports reachable from the entry. This is a driver hint,
# not a resolver. The Vela loader still checks every module and import.
# Never inspect a symlink, pipe or arbitrary filename from a source line.
project_imports() (
    LC_ALL=C
    export LC_ALL
    set -f
    case "$1" in */*) dir=${1%/*}/ ;; *) dir= ;; esac
    seen=' '
    count=1
    while [ "$#" -gt 0 ]; do
        file=$1
        shift
        [ ! -L "$file" ] && [ -f "$file" ] || continue
        # The matches contain only the keyword, whitespace and an ASCII
        # identifier. Match the loader's 1024-module limit even on cycles.
        imports=$(grep -aEo -m 1024 '^[[:blank:]]*import[[:blank:]]+[a-zA-Z_][a-zA-Z_0-9]*' <"$file") || [ "$?" = 1 ] || exit 1
        for name in $imports; do
            case "$name" in
                import|net|json|linuxsys|ui|scan|builder|hex|modelcheck|taskgroup|fs|flate|regex|batch) continue ;;
                sqlite) echo sqlite; exit 0 ;;
                http) continue ;;
            esac
            case "$seen" in *" $name "*) continue ;; esac
            [ "$count" -lt 1024 ] && [ "${#name}" -le 251 ] || continue
            seen="$seen$name "
            count=$((count + 1))
            # Match the loader's entry-root search. Never substitute a
            # package for a dangling or inaccessible sibling.
            candidate="$dir$name.vel"
            if [ ! -e "$candidate" ] && [ ! -L "$candidate" ] &&
               [ ! -L "${dir}packages" ] && [ ! -L "${dir}packages/$name" ]; then
                candidate="${dir}packages/$name/$name.vel"
            fi
            set -- "$@" "$candidate"
        done
    done
    echo ordinary
)

# Only ordinary host builds may opt into the trusted SQLite adapter.
# A target override, --no-foreign or a native manifest has its own rules.
sqlite_host() {
    case "$1:$2" in
        build:|build:-o|run:|run:--|asm:|asm:-o) ;;
        *) return 1 ;;
    esac
    case "$system:$(uname -m):${VELA_REFERENCE_ARM64:-0}" in
        Linux:x86_64:0|Darwin:arm64:*) return 0 ;;
        *) return 1 ;;
    esac
}

standalone_bootstrap() {
    [ "$#" = 1 ] || { echo "usage: ./vela $1" >&2; exit 1; }
    if [ "${VELA_DRIVER-}" = reference ] && [ "$1" != bootstrap-core ]; then
        if [ "$system" = Darwin ]; then
            exec sh "$root/tools/darwin/bootstrap.sh" reference
        fi
        set --
        if [ "$(uname -m)" = x86_64 ] && [ "${VELA_REFERENCE_ARM64:-0}" != 1 ]; then set -- --x86-64; fi
        sh "$core_dir/build.sh" "$@" rebuild
        exec sh "$core_dir/build.sh" "$@" reference
    fi
    if [ "$system" = Darwin ]; then
        exec sh "$root/tools/darwin/bootstrap.sh" rebuild
    fi
    if [ "$(uname -m)" = x86_64 ] && [ "${VELA_REFERENCE_ARM64:-0}" != 1 ]; then
        exec sh "$core_dir/build.sh" --x86-64 rebuild
    fi
    exec sh "$core_dir/build.sh" rebuild
}
# Only cache tests whose outcome is determined by their Vela sources.
# Plain "vela test" and "verify" always exercise the complete compiler.
source_tests() {
    selection=$1
    shift
    if [ "$selection" = --all ]; then export VELA_INCREMENTAL=refresh; fi
    if [ "$#" = 0 ]; then set -- .; fi
    for item do
        if [ -d "$item" ]; then
            found=no
            for file in "$item"/*.vel; do
                [ -f "$file" ] || continue
                case "${file##*/}" in test_*.vel|*_test.vel) ;; *) continue ;; esac
                found=yes
                sh "$core_dir/hosted.sh" test-source "$file"
            done
            if [ "$found" = no ]; then echo "No Vela tests in $item" >&2; exit 1; fi
        else
            case "$item" in *.vel) ;; *) echo "Expected a Vela test or directory" >&2; exit 1 ;; esac
            sh "$core_dir/hosted.sh" test-source "$item"
        fi
    done
    exit 0
}

standalone_tests() {
    if [ "${VELA_DRIVER-}" = reference ]; then
        python3 -B "$root/packages/vela/bootstrap/reference/reference_test.py"
        python3 -B "$root/packages/vela/bootstrap/recovery/recovery_test.py"
        python3 -B "$root/packages/vela/bootstrap/recovery/spelling_test.py"
        python3 -B "$root/packages/vela/bootstrap/explain/explain_test.py"
        python3 -B "$root/packages/vela/tests/wasm.py"
        python3 -B "$root/packages/vela/bootstrap/wasm/wasm_test.py"
        if [ "$system" = Darwin ]; then exec python3 -B "$root/tools/darwin/test_bootstrap.py"; fi
        exit 0
    fi
    if [ "$system" = Darwin ]; then
        exec python3 -B "$root/tools/darwin/test_bootstrap.py"
    fi
    exec sh "$root/tools/linux/test-selfhost.sh"
}
# GPU execution is a property of one build command. No manifest, import or
# variable can request it. The value of -o and everything after -- belong
# to the caller even if they spell the flag.
gpu_fail() { echo "$*" >&2; exit 1; }
gpu_requested() {
    value=no
    for option do
        if [ "$value" = yes ]; then value=no; continue; fi
        case "$option" in
            --with-gpu) return 0 ;;
            --) return 1 ;;
            -o) value=yes ;;
        esac
    done
    return 1
}
# Reject every unsupported combination before preparing a tool or looking
# at the output. Pass one canonical order of options to the hosted driver.
gpu_command() {
    operation=$1
    shift
    case "$operation" in
        build|run|explain) ;;
        *) gpu_fail "--with-gpu works only with vela build, vela run and vela explain" ;;
    esac
    [ "$system:$(uname -m)" = Darwin:arm64 ] || gpu_fail "--with-gpu requires Apple Silicon"
    case "$operation" in
        build) usage="usage: ./vela build FILE --with-gpu [-o EXE]" ;;
        run) usage="usage: ./vela run FILE --with-gpu [-- ARGS...]" ;;
        *) usage="usage: ./vela explain FILE --with-gpu [--json]" ;;
    esac
    case "$1" in -*) gpu_fail "$usage" ;; esac
    entry=$1
    shift
    requested=no
    output=
    json=
    while [ "$#" -gt 0 ]; do
        case "$operation:$1" in
            *:--with-gpu)
                [ "$requested" = no ] || gpu_fail "duplicate --with-gpu"
                requested=yes ;;
            *:--self-hosted) export VELA_DRIVER=self-hosted ;;
            build:-o)
                [ -z "$output" ] || gpu_fail "duplicate -o"
                [ -n "${2-}" ] || gpu_fail "$usage"
                output=$2
                shift ;;
            explain:--json)
                [ -z "$json" ] || gpu_fail "duplicate --json"
                json=$1 ;;
            run:--) break ;;
            *:--sqlite|*:--package|*:--native|*:--sysroot|*:--target|*:--no-foreign)
                gpu_fail "--with-gpu cannot be combined with $1" ;;
            *) gpu_fail "$usage" ;;
        esac
        shift
    done
    case "${VELA_DRIVER-default}" in
        default|self-hosted) ;;
        *) gpu_fail "--with-gpu cannot be combined with VELA_DRIVER=$VELA_DRIVER" ;;
    esac
    if [ "${VELA_DRIVER-}" != self-hosted ] && [ "${VELA_STAGE:-0}" != 0 ]; then
        gpu_fail "--with-gpu cannot be combined with VELA_STAGE=$VELA_STAGE"
    fi
    if [ "${VELA_LINKER+x}" ]; then gpu_fail "--with-gpu cannot be combined with VELA_LINKER"; fi
    if [ "$(project_imports "$entry")" = sqlite ]; then
        gpu_fail "--with-gpu cannot be combined with import sqlite"
    fi
    if [ -n "$output" ]; then set -- -o "$output"; fi
    if [ -n "$json" ]; then set -- "$json"; fi
    exec sh "$core_dir/hosted.sh" "$operation" "$entry" --with-gpu "$@"
}
# An explicit self-hosted command never enters the legacy toolchain,
# even when the caller normally selects that driver or a numbered stage.
case "${1-}" in
    test) if [ "${2-}" = --self-hosted ]; then export VELA_DRIVER=self-hosted; fi ;;
    check|map|brief|explain|asm|build|run)
        if [ "${3-}" = --self-hosted ]; then export VELA_DRIVER=self-hosted; fi ;;
esac
case "${1-}" in
    build|run|check|map|brief|explain|asm|test)
        if gpu_requested "$@"; then gpu_command "$@"; fi ;;
esac
if [ "${VELA_DRIVER-}" = legacy ]; then return 0; fi
case "${1-}" in
    test)
        if [ "$#" = 2 ] && [ "$2" = --self-hosted ]; then standalone_tests; fi ;;
    fix)
        if [ ! -f "$root/tools/fix.py" ]; then return 0; fi
        shift
        exec python3 -B "$root/tools/fix.py" "$@" ;;
    derive) shift; exec python3 -B "$root/tools/derive.py" "$@" ;;
    bootstrap-core) standalone_bootstrap "$@" ;;
    check|map|brief|explain|asm|build|run)
        if [ "${3-}" = --self-hosted ]; then
            if sqlite_host "$1" "${4-}" && [ "$(project_imports "$2")" = sqlite ]; then
                operation=$1
                entry=$2
                shift 3
                exec sh "$core_dir/hosted.sh" "$operation" "$entry" --sqlite "$@"
            fi
            exec sh "$core_dir/hosted.sh" "$@"
        fi ;;
esac
case "${VELA_DRIVER-default}" in
    default|self-hosted|reference) ;;
    *) echo "VELA_DRIVER must be default, self-hosted, reference or legacy" >&2; exit 1 ;;
esac
case "${VELA_STAGE:-0}" in
    0) ;;
    1|2) if [ "${VELA_DRIVER-}" != self-hosted ]; then export VELA_DRIVER=reference; fi ;;
    *) echo "Use VELA_STAGE=0, 1 or 2" >&2; exit 1 ;;
esac
if [ "${VELA_LINKER+x}" ]; then
    case "$system:${1-}" in
        Linux:build|Linux:run|Linux:bootstrap-link)
            # VELA_LINKER historically selects the ARM64 Vela ELF linker.
            export VELA_REFERENCE_ARM64=1 ;;
        *) return 0 ;;
    esac
fi
case "${1-}" in
    app) shift; exec sh "$root/tools/darwin/app.sh" "$@" ;;
    library) shift; exec sh "$root/tools/library/build.sh" "$@" ;;
    --version|-V)
        [ "$#" = 1 ] || return 0
        arch=arm64
        if [ "$(uname -m)" = x86_64 ] && [ "${VELA_REFERENCE_ARM64:-0}" != 1 ]; then arch=x86_64; fi
        if [ "$system" = Darwin ]; then system=macOS; fi
        printf 'vela 0.9.0-dev (%s %s)\n' "$arch" "$system"
        exit 0 ;;
    --help|-h|help|'')
        cat <<'HELP'
vela 0.9.0-dev · standalone compiler

  vela run FILE [-- ARGS...]          Build and run a program
  vela build FILE --package ui -o EXE  Link the AppKit package on Apple Silicon
  vela build|run FILE --native FILE.link  Link trusted adapters (Apple Silicon or Linux x86-64)
  vela build FILE --target wasm32-vela|x86_64-windows-gnu -o FILE  Build a resumable application
  vela build FILE [-o EXE]            Build an executable
  vela build|run FILE --with-gpu      Offer eligible loops to Metal (Apple Silicon)
  vela app FILE --name NAME --id IDENTIFIER -o PATH.app [--resource FILE]...  (Apple Silicon)
  vela library FILE --export NAME -o LIB.a  Export a static library and C header
  vela derive json FILE --record NAME -o OUTPUT.vel
      [--rename FIELD=KEY]... [--omit-empty FIELD]...
  vela check FILE [--json]            Check a program or library
  vela fix FILE [--write]             Preview or apply checked entry-file edits
  vela explain FILE [--json]          Inspect optimization opportunities
  vela explain FILE --with-gpu [--json]  Show which loops can run on the GPU and why others cannot
  vela asm FILE [-o FILE.s]           Emit the ARM64 assembly listing
  vela brief FILE [--module NAME | --symbol NAME] [--entry FILE] [--json]
  vela map FILE [--module NAME [--offset N] | --symbol NAME] [[--limit BYTES] --json]
  vela primer                         Print the language guide
  vela bootstrap | rebuild            Reproduce the standalone tools
  vela bootstrap-link                 Reproduce the Linux ARM64 Vela linker
  vela test                           Test the standalone toolchain
  vela test --changed|--all [PATH...] Run deterministic Vela test files
  vela bench | verify                 Linux x86-64 comparisons against Rust and Blood

Use --self-hosted after FILE to require this compiler.
On Apple Silicon and Linux x86-64, build, run and asm detect import sqlite
automatically. To select the SQLite adapter explicitly, use --sqlite after FILE.
VELA_DRIVER=reference selects the Vela reference stages (VELA_STAGE=0, 1 or 2).
Use --target wasm32-unknown-unknown -o FILE.wasm for a WebAssembly library.
On Linux, use --target aarch64-linux-freestanding -o EXE for a static ARM64 executable.
HELP
        exit 0 ;;
    primer) [ "$#" = 1 ] || return 0; exec cat "$root/docs/primer.md" ;;
    bootstrap-link)
        [ "$system" = Linux ] && [ "$#" = 1 ] || return 0
        export VELA_REFERENCE_ARM64=1
        exec sh "$root/tools/linux/bootstrap-link.sh" "$root" ;;
    bootstrap|rebuild) standalone_bootstrap "$@" ;;
    test)
        case "${2-}" in --changed|--all) shift; source_tests "$@" ;; esac
        [ "$#" = 1 ] || return 0
        standalone_tests ;;
    bench|verify)
        [ "$system:$(uname -m):${VELA_REFERENCE_ARM64:-0}" = Linux:x86_64:0 ] || return 0
        export VELA_DRIVER=self-hosted
        command=$1
        shift
        if [ "$command" = verify ]; then
            sh "$root/tools/linux/test-selfhost.sh"
            set -- --strict "$@"
        fi
        exec python3 -B "$root/bench/run.py" "$@" ;;
    tokens)
        [ -f "$root/apps/vela-tokens/report.vel" ] && sqlite_host run -- || return 0
        shift
        exec sh "$core_dir/hosted.sh" run "$root/apps/vela-tokens/report.vel" --sqlite -- "$@" ;;
    web)
        shift
        exec python3 "$root/packages/vela-web/cli.py" "$@" ;;
    agent) shift; exec python3 "$root/tools/agent.py" "$@" ;;
    brief|map|explain) ;;
    check|asm)
        if [ "$1:${3-}" = asm:--sqlite ]; then exec sh "$core_dir/hosted.sh" "$@"; fi
        if [ "$#" != 2 ]; then
            case "$1:${3-}" in check:--json|asm:-o) ;; *) return 0 ;; esac
        fi ;;
    build|run)
        case "${3-}" in
            --package)
                if [ "$system" = Darwin ] && [ "${4-}" = ui ]; then
                    exec sh "$core_dir/hosted.sh" "$@"
                fi
                echo "expected --package ui on Apple Silicon" >&2; exit 1 ;;
            --sqlite) exec sh "$core_dir/hosted.sh" "$@" ;;
            --native)
                case "$system:$(uname -m):${VELA_REFERENCE_ARM64:-0}" in
                    Linux:x86_64:0|Darwin:arm64:*) exec sh "$core_dir/hosted.sh" "$@" ;;
                esac
                return 0 ;;
            ''|-o|--) ;;
            --no-foreign)
                [ "$system" = Linux ] || return 0
                exec sh "$core_dir/hosted.sh" "$@" ;;
            --target)
                if [ "$system:$1:${4-}" = Linux:build:aarch64-linux-freestanding ]; then
                    exec sh "$core_dir/hosted.sh" "$@"
                fi
                if [ "$1:${4-}" = build:wasm32-unknown-unknown ]; then
                    exec sh "$core_dir/hosted.sh" "$@"
                fi
                [ "$system" = Linux ] || return 0
                case "$1:${4-}:${5-}" in
                    build:aarch64-linux-gnu:|build:aarch64-linux-gnu:-o) ;;
                    build:x86_64-linux-gnu:|build:x86_64-linux-gnu:-o|run:x86_64-linux-gnu:|run:x86_64-linux-gnu:--)
                        exec sh "$core_dir/hosted.sh" "$@" ;;
                    *) return 0 ;;
                esac ;;
            *) return 0 ;;
        esac ;;
    *) return 0 ;;
esac
[ "$#" -ge 2 ] || return 0
# Checks inspect native signatures without invoking an adapter.
case "$1" in check|map|brief|explain) exec sh "$core_dir/hosted.sh" "$@" ;; esac
# The --sqlite loader mode still rejects every user extern declaration.
if [ "$(project_imports "$2")" = sqlite ]; then
    if sqlite_host "$1" "${3-}"; then
        operation=$1
        entry=$2
        shift 2
        exec sh "$core_dir/hosted.sh" "$operation" "$entry" --sqlite "$@"
    fi
    [ "${VELA_DRIVER-default}" = self-hosted ] || return 0
fi
exec sh "$core_dir/hosted.sh" "$@"
