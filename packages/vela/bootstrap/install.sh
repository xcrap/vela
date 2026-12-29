# Publish only fully checked drivers. Stamp both with the build start so
# edits made during verification force another rebuild on the next use.
install_stages() {
    touch -r "$1/started" "$1/one/vela" "$1/two/vela"
    mkdir -p "$build/vela-host"
    for artifact in entry.o libvela_host.a manifest.json; do
        mv -f "$1/host/$artifact" "$build/vela-host/$artifact"
    done
    mv -f "$1/one/vela" "$build/vela-bootstrap"
    mv -f "$1/two/vela" "$build/vela-stage2"
    echo "Built .build/vela-bootstrap and .build/vela-stage2 with Vela compiler modules"
}
