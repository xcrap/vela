#!/bin/sh
# Append to a core runtime. Select complete checked Linux adapters, using
# only shell builtins. The core owns startup, arguments and all storage.
set -eu
case "$0" in */*) here=${0%/*} ;; *) here=. ;; esac

adapters() {
    emit=no
    while IFS= read -r line; do
        case "$1:$line" in
            free:entry\ _vx_fail) break ;;
            free:entry\ _start|free:entry\ _vx_ext_osSetOption|host:entry\ _vx_ext_osArg)
                emit=no
                continue ;;
        esac
        case "$line" in
            '.macro entry '*) continue ;;
            '.macro '*) emit=yes ;;
            'entry _vx_ext_os'*)
                printf '\n.text\n.Ksys_%s:\n' "${line#entry _vx_ext_}"
                emit=yes
                continue ;;
            'entry _exit'|'entry _write')
                printf '\n.text\n.Ksys%s:\n' "${line#entry }"
                emit=yes
                continue ;;
        esac
        [ "$emit" = yes ] || continue
        case "$line" in
            *'.Linitial_stack'*) line="${line%%.Linitial_stack*}.Kargs${line#*.Linitial_stack}" ;;
            *' _write'|*' _exit') line="${line%_*}.Ksys_${line##*_}" ;;
        esac
        printf '%s\n' "$line"
    done
}

adapters free <"$here/../../src/freestanding.s"
adapters host <"$here/../../src/hostsys_linux.s"
# Export the host adapter names used by Vela listings. The runtime
# also calls the same entry points through its internal vc_ labels.
while IFS= read -r line; do
    case "$line" in
        vc_os*:*) name=${line%%:*}; printf 'vx_host_%s:\n' "${name#vc_}" ;;
    esac
    printf '%s\n' "$line"
done <"$here/linux.s"
# Keep the Linux child launch sequence out of Darwin's runtime.
while IFS= read -r line; do printf '%s\n' "$line"; done <"$here/process.s"
