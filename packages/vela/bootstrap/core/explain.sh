# Invoked after successful checking. Compare two real optimizer listings.
# Neither the original nor the candidate is linked or run.
run_tool "$stage/vela-explain" --plan "$entry" "$stage/program.vel" "$stage/trial.vel" "$stage/snapshot.vel"
if [ -f "$stage/trial.vel" ]; then
    run_tool "$stage/vela-optimize" "$stage/program.s" >"$stage/before.s"
    if run_tool "$stage/vela-core" --check "$stage/trial.vel" >"$stage/trial.s" 2>"$stage/trial-error"; then
        run_tool "$stage/vela-optimize" "$stage/trial.s" >"$stage/after.s"
    fi
fi
format=--text
if [ "$json" = yes ]; then format=--json; fi
run_tool "$stage/vela-explain" "$format" "$stage/snapshot.vel" "$stage/program.vel" \
    "$stage/before.s" "$stage/after.s" "$input"
exit 0
