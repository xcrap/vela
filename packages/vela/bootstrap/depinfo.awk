# Converts rustc dep-info into one input path per line (spaces unescaped).
# Uses the per-file "path:" rules rustc appends after the target rule.
NR > 1 && !/^#/ && /:$/ {
    line = substr($0, 1, length($0) - 1)
    gsub(/\\ /, " ", line)
    # Generated objects and symbols in the temporary staging directory
    # disappear after the build. Only embedded Vela inputs, the primer and
    # the signature list belong here.
    # The Linux driver has no generated includes. It needs all inputs,
    # including Rust sources and embedded assembly, for freshness checks.
    if (all_inputs || line ~ /[.](vel|md|txt)$/) print line
}
