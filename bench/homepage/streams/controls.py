"""Controls that help attribute the stream results on Apple Silicon.

They are published beside the main comparison and never replace it. Every
program starts from the pinned driver, and each change below replaces an exact
piece of its source, so an unexpected upstream edit stops the build.

parse      Validate and decode everything and count bytes, but skip the hash.
lanes      Give each rival the same idea Vela uses for long strings, folding
           several independent hashes at a time. Vela is unchanged.
kernel     Link Vela's own hashSpans kernel into every rival and send it all
           keys and strings. The kernel sums a batch with less work than any
           set of separate hashes, so this is the strongest form of the idea.
utf8-each  Vela checks the encoding when it reads the file. Here it repeats
           the check before every pass. The rivals are unchanged.
parse-each The parse control with this check in Vela, which puts the same work
           into every pass of all four programs.
utf8-once  Rust and simdjson check the encoding once per process, like Vela.
           Blood has no such entry point and is unchanged.
ideal      Rivals with the kernel and a single encoding check.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import statistics

import build
import corpora
import run
import variants
from variants import lock

HERE = Path(__file__).resolve().parent / "controls"
# Strings folded at a time by each rival. `--search` measures 4, 6 and 8.
LANES = {"blood": 8, "rust": 8, "simdjson": 8}


def patch(text, *changes):
    """Apply (old, new) or (old, new, count) replacements that must all match."""
    for old, new, *count in changes:
        wanted = count[0] if count else 1
        if text.count(old) != wanted:
            raise ValueError(f"expected {wanted} of {old[:80]!r}, found {text.count(old)}")
        text = text.replace(old, new)
    return text


def assembly():
    """Return kernel.c with Vela's hash kernel as embedded Apple assembly."""
    spec = importlib.util.spec_from_file_location("darwin_assembly", build.ROOT / "tools/darwin/assembly.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    folder = build.ROOT / "packages/vela-json/src/arm64"
    source = "\n".join((folder / name).read_text() for name in ("macros.s", "hash.s") if (folder / name).exists())
    hooks = dict(re.findall(r"^// hook user_9600_json_(\w+) (\.\w+)$", source, re.M))
    if "hashSpans" not in hooks:
        raise ValueError("hash.s has no hashSpans kernel")
    # Batches have no escapes, so no other function of the module is reached.
    stubs = [f"{label}_body:\n    " + ("b _control_body" if name == "hashSpans" else "brk #1")
             for name, label in hooks.items()]
    text = "\n".join([".arch_extension dotprod", ".text", ".p2align 4", ".globl _control_kernel", "_control_kernel:",
                      "    b " + hooks["hashSpans"], *stubs, *tool.apple(source), ".text", ""])
    # A C object may be split at ordinary labels. Keep the kernel in one piece.
    text = re.sub(r"\.N(?=\w)", "LN", text)
    lines = "\n".join("    " + json.dumps(line + "\n") for line in text.split("\n") if line.strip())
    return (HERE / "kernel.c").read_text() + f"\n__asm__(\n{lines});\n"


def simdjson(text, parse=False, lanes=0, kernel=False, once=False):
    if parse:
        text = patch(text, ("    uint64_t h = 14695981039346656037ULL;\n", "    uint64_t h = 0;\n"),
                     ("    for (size_t i = 0; i < n; i++) {\n        h = (h ^ static_cast<uint64_t>(p[i])) * 1099511628211ULL;\n"
                      "    }\n", "    (void)p;\n    (void)n;\n"))
    if lanes:
        text = patch(
            text, ('#include "simdjson.h"\n',
                   f'#include "simdjson.h"\n#define LANES {lanes}\n#include "lanes.h"\n\nstatic Lanes lanes;\n'),
            # The DOM walk keeps the original hash. Only On Demand is measured.
            ("            err = val.get_string().get(sv);\n            if (err) return err;\n            st.strs++;\n"
             "            st.str_bytes += (uint64_t)sv.size();\n"
             "            st.str_hash += fnv1a_bytes(sv.data(), sv.size());\n",
             "            err = val.get_string().get(sv);\n            if (err) return err;\n            st.strs++;\n"
             "            st.str_bytes += (uint64_t)sv.size();\n"
             "            lanes.add(sv.data(), sv.size(), st.str_hash);\n"),
            # The next call to iterate reuses the string buffer.
            ("    if (!doc.at_end()) return simdjson::TRAILING_CONTENT;\n",
             "    lanes.flush(st.str_hash);\n    if (!doc.at_end()) return simdjson::TRAILING_CONTENT;\n"))
    if kernel:
        text = patch(
            text, ('#include "simdjson.h"\n',
                   '#include "simdjson.h"\n#include "kernel.h"\n\nstatic Kernel key_hashes, str_hashes;\n'),
            ("        std::string_view k;\n        err = field.unescaped_key().get(k);\n        if (err) return err;\n"
             "        st.keys++;\n        st.key_bytes += (uint64_t)k.size();\n"
             "        st.key_hash += fnv1a_bytes(k.data(), k.size());\n",
             "        err = key_hashes.decode(field.key(), st.key_bytes, st.key_hash);\n        if (err) return err;\n"
             "        st.keys++;\n"),
            ("            std::string_view sv;\n            err = val.get_string().get(sv);\n"
             "            if (err) return err;\n            st.strs++;\n            st.str_bytes += (uint64_t)sv.size();\n"
             "            st.str_hash += fnv1a_bytes(sv.data(), sv.size());\n",
             "            simdjson::ondemand::raw_json_string raw;\n            err = val.get_raw_json_string().get(raw);\n"
             "            if (err) return err;\n            err = str_hashes.decode(raw, st.str_bytes, st.str_hash);\n"
             "            if (err) return err;\n            st.strs++;\n"),
            ("    Stats st;\n    if (", "    key_hashes.reserve(json.size());\n    str_hashes.reserve(json.size());\n"
             "    Stats st;\n    if ("),
            ("    std::printf(\"iters=", "    key_hashes.flush(st.key_hash);\n    str_hashes.flush(st.str_hash);\n"
             "    std::printf(\"iters="))
    if once:
        # The library is also built with SIMDJSON_UTF8VALIDATION=0.
        text = patch(text, ("    Stats st;\n    if (", "    if (!simdjson::validate_utf8(json.data(), json.size())) "
                            "{ std::fprintf(stderr, \"invalid UTF-8\\n\"); return 1; }\n\n    Stats st;\n    if ("))
    return text


def rust(text, parse=False, lanes=0, kernel=False, once=False):
    if parse:
        text = patch(text, ("    Wrapping(s.bytes().fold(14695981039346656037u64, |h, b| {\n"
                            "        (h ^ u64::from(b)).wrapping_mul(1099511628211)\n    }))\n",
                            "    let _ = s;\n    Wrapping(0)\n"))
    if lanes:
        text = patch(
            text, ("    num_bits: Wrapping<u64>,\n", "    num_bits: Wrapping<u64>,\n    lanes: Lanes,\n"),
            ("struct Key<'s>", patch((HERE / "lanes.rs").read_text(),
                                     ("const COUNT: usize = 8;", f"const COUNT: usize = {lanes};")) +
             "\nstruct Key<'s>"),
            ("        self.strings += 1;\n        self.str_bytes += s.len() as u64;\n        self.str_hash += hash(s);\n"
             "        Ok(())\n    }\n",
             "        self.strings += 1;\n        self.str_bytes += s.len() as u64;\n"
             "        self.lanes.copied(s, &mut self.str_hash);\n        Ok(())\n    }\n"
             "    fn visit_borrowed_str<E>(self, s: &'de str) -> Result<(), E> {\n"
             "        self.strings += 1;\n        self.str_bytes += s.len() as u64;\n"
             "        // The document outlives every flush.\n"
             "        unsafe { self.lanes.borrowed(s, &mut self.str_hash) };\n        Ok(())\n    }\n"),
            ("        de.end()?;\n", "        de.end()?;\n        st.lanes.flush(&mut st.str_hash);\n"))
    if kernel:
        text = patch(
            text, ("    num_bits: Wrapping<u64>,\n",
                   "    num_bits: Wrapping<u64>,\n    key_hashes: Kernel,\n    str_hashes: Kernel,\n"),
            ("struct Key<'s>", (HERE / "kernel.rs").read_text() + "\nstruct Key<'s>"),
            ("        self.0.key_hash += hash(s);\n", "        self.0.key_hashes.add(s, &mut self.0.key_hash);\n"),
            ("        self.str_hash += hash(s);\n", "        self.str_hashes.add(s, &mut self.str_hash);\n"),
            ("    println!(\n", "    st.key_hashes.flush(&mut st.key_hash);\n    st.str_hashes.flush(&mut st.str_hash);\n"
             "    println!(\n"))
    if once:
        text = patch(text, ("    let mut st = Stats::default();\n",
                            "    let data = std::str::from_utf8(&data)?;\n    let mut st = Stats::default();\n"),
                     ("serde_json::Deserializer::from_slice(&data)", "serde_json::Deserializer::from_str(data)"))
    return text


def blood_fold(lanes):
    """Write the fold for a number of lanes. Blood scalars stay in registers, arrays may not."""
    def each(line):
        return "\n".join(line.replace("#", str(k)) for k in range(lanes))

    return """
// Long strings wait here as decoded bytes, because the reader reuses both its
// scratch buffer and its borrow of the input. An entry of ends closes a string.
priv struct Lanes {
    text: std.bytes.Bytes,
    ends: Vec<u64>,
}

priv fn fold(bs: [u8], start: u64, n: u64, seed: u64) -> u64 {
    let part = bs[start..start + n]
    let h: u64 = seed
    let i: u64 = 0u64
    while i < n {
        h = (h ^ part[i].to_u64()).wrapping_mul(1099511628211u64)
        i = i + 1u64
    }
    h
}

priv fn flush(mut q: Lanes) -> u64 {
    let basis: u64 = 14695981039346656037u64
    let prime: u64 = 1099511628211u64
    let sum: u64 = 0u64
    let count: u64 = q.ends.len()
    let text = q.text.view_of()
    let next: u64 = 0u64
    let from: u64 = 0u64
    if count >= """ + str(lanes) + """u64 {
""" + each("""        let at#: u64 = from
        let left#: u64 = q.ends[next] - from
        let h#: u64 = basis
        from = q.ends[next]
        next = next + 1u64""") + """
        let full: bool = true
        while full {
            let n: u64 = left0
""" + "\n".join(f"            if left{k} < n {{ n = left{k} }}" for k in range(1, lanes)) + "\n" + \
        each("            let p# = text[at#..at# + n]") + """
            let i: u64 = 0u64
            while i < n {
""" + each("                h# = (h# ^ p#[i].to_u64()).wrapping_mul(prime)") + """
                i = i + 1u64
            }
""" + each("""            at# = at# + n
            left# = left# - n
            if left# == 0u64 {
                sum = sum.wrapping_add(h#)
                h# = 0u64
                if next < count {
                    at# = from
                    left# = q.ends[next] - from
                    h# = basis
                    from = q.ends[next]
                    next = next + 1u64
                } else { full = false }
            }""") + """
        }
""" + each("        if left# > 0u64 { sum = sum.wrapping_add(fold(text, at#, left#, h#)) }") + """
    }
    while next < count {
        sum = sum.wrapping_add(fold(text, from, q.ends[next] - from, basis))
        from = q.ends[next]
        next = next + 1u64
    }
    q.text.clear()
    q.ends.clear()
    sum
}
"""


BLOOD_KERNEL = """
extern service Hashing {
    fn control_fold(@ptr mut text: [u8], size: u64, @ptr ends: [u64], count: u64) -> u64 = "control_fold"
}

// Eight bytes for the length, then decoded strings. The buffer keeps 16 spare
// bytes, and an entry of ends closes a string.
priv struct Kernel {
    text: std.bytes.Bytes,
    size: u64,
    ends: Vec<u64>,
}

priv fn fresh() -> Kernel {
    Kernel { text: std.bytes.Bytes.zeroed(65568u64), size: 0u64, ends: Vec.with_capacity<u64>(1024u64) }
}

priv fn flush(mut q: Kernel) -> u64 needs { Hashing } {
    if q.ends.len() == 0u64 { return 0u64 }
    let sum = Hashing.control_fold(mut q.text.slice_mut(0u64, 65568u64), q.size, q.ends.view_of(), q.ends.len())
    q.size = 0u64
    q.ends.clear()
    sum
}

@inline
priv fn push(mut q: Kernel, text: [u8]) -> u64 needs { Hashing } {
    let n: u64 = text.len()
    if n > 65536u64 { return fnv1a_bytes(text) }
    let sum: u64 = 0u64
    if q.size + n > 65536u64 || q.ends.len() == 1024u64 { sum = flush(mut q) }
    q.text.copy_from_slice(8u64 + q.size, text, 0u64, n)
    q.size = q.size + n
    q.ends.push(q.size)
    sum
}
"""


def blood(text, parse=False, lanes=0, kernel=False):
    if parse:
        text = patch(text, ("    let h: u64 = 14695981039346656037u64\n    let n: u64 = bs.len()\n"
                            "    let i: u64 = 0u64\n    while i < n {\n"
                            "        h = (h ^ bs[i].to_u64()).wrapping_mul(1099511628211u64)\n"
                            "        i = i + 1u64\n    }\n    h\n", "    0u64\n"))
    if lanes:
        text = patch(
            text, ("@inline(always)\npriv fn walk_pull_kind(", blood_fold(lanes) + "\n@inline(always)\npriv fn walk_pull_kind("),
            ("mut scratch: std.bytes.Bytes)", "mut scratch: std.bytes.Bytes, mut q: Lanes)", 3),
            ("mut st, mut scratch)?", "mut st, mut scratch, mut q)?", 5),
            ("            st.str_hash = st.str_hash.wrapping_add(fnv1a_bytes(text))\n",
             "            if text.len() < 32u64 || text.len() > 65536u64 {\n"
             "                st.str_hash = st.str_hash.wrapping_add(fnv1a_bytes(text))\n            } else {\n"
             "                if q.text.len() + text.len() > 65536u64 {\n"
             "                    st.str_hash = st.str_hash.wrapping_add(flush(mut q))\n                }\n"
             "                q.text.push_bytes(text)\n                q.ends.push(q.text.len())\n            }\n"),
            ("        let scratch = std.bytes.Bytes.new()\n",
             "        let scratch = std.bytes.Bytes.new()\n"
             "        let q = Lanes { text: std.bytes.Bytes.with_capacity(65536u64), ends: Vec.with_capacity<u64>(2048u64) }\n"),
            ("        return format_stats(iters, st)\n",
             "        st.str_hash = st.str_hash.wrapping_add(flush(mut q))\n        return format_stats(iters, st)\n"))
    if kernel:
        text = patch(
            text, ("@inline(always)\npriv fn walk_pull_kind(", BLOOD_KERNEL + "\n@inline(always)\npriv fn walk_pull_kind("),
            ("mut scratch: std.bytes.Bytes) fails",
             "mut scratch: std.bytes.Bytes, mut kq: Kernel, mut sq: Kernel) needs { Hashing } fails", 3),
            ("mut st, mut scratch)?", "mut st, mut scratch, mut kq, mut sq)?", 5),
            ("st.str_hash.wrapping_add(fnv1a_bytes(text))", "st.str_hash.wrapping_add(push(mut sq, text))"),
            ("st.key_hash.wrapping_add(fnv1a_bytes(key))", "st.key_hash.wrapping_add(push(mut kq, key))"),
            ("        let scratch = std.bytes.Bytes.new()\n",
             "        let scratch = std.bytes.Bytes.new()\n        let kq = fresh()\n        let sq = fresh()\n"),
            ("        return format_stats(iters, st)\n",
             "        st.key_hash = st.key_hash.wrapping_add(flush(mut kq))\n"
             "        st.str_hash = st.str_hash.wrapping_add(flush(mut sq))\n        return format_stats(iters, st)\n"),
            ("needs { std.sys.Fs } fails", "needs { std.sys.Fs, Hashing } fails"),
            ("    provide { std.sys.SystemFs,", "    provide { Hashing, std.sys.SystemFs,"))
    return text


def vela(text, parse=False, each=False):
    if parse:
        # Decode escaped strings into a reused buffer as the Blood and Rust
        # readers do, and take the size of every other string from its span.
        text, calls = re.subn(r"json\.hashSpans\(doc, mut (keys|strings), (state\[\d+\]), offsetBasis, prime, mut (\w+)\)",
                              r"decodeSpans(doc, \1, \2, mut decoded, mut \3)", text)
        if calls != 2:
            raise ValueError(f"expected two calls of hashSpans, found {calls}")
        text = patch(
            text, ("fn sum(values", (HERE / "sizes.vel").read_text() + "\nfn sum(values"),
            ("mut stats: u64[]) {", "mut decoded: u8[], mut stats: u64[]) {"),
            (", mut stats)\n", ", mut decoded, mut stats)\n"),
            ("    stats = array(13)\n", "    stats = array(13)\n    decoded = heap(doc.len)\n"))
    if each:
        # scan.utf8 checks a borrowed view, so no pass copies the document.
        loop = "    for i in 0..u64(count.value) {\n"
        reader = "document" if "fn document(" in text else "readFile"
        load = f"    doc = {reader}(arg(1))?\n"
        text = patch(text, (load, load + "    source = scan.asBytes(doc)?\n"),
                     (loop, loop + '        if !scan.utf8(source, 0, source.len) { fail("invalid UTF-8") }\n'))
    return text


CONTROLS = {
    "parse": {"vela": "parse", "blood": "parse", "rust": "parse", "simdjson": "parse"},
    "lanes": {"blood": "lanes", "rust": "lanes", "simdjson": "lanes"},
    "kernel": {"blood": "kernel", "rust": "kernel", "simdjson": "kernel"},
    "utf8-each": {"vela": "each"},
    "parse-each": {"vela": "parse each", "blood": "parse", "rust": "parse", "simdjson": "parse"},
    "utf8-once": {"rust": "once", "simdjson": "once"},
    "ideal": {"blood": "kernel", "rust": "kernel once", "simdjson": "kernel once"},
}


def binary(lang, change):
    return f"{lang}-{change.replace(' ', '-')}"


def drivers(name):
    """Return the four commands of a control in the usual order."""
    changed = CONTROLS[name]
    return {lang: [binary(lang, changed[lang]), *command[1:]] if lang in changed else command
            for lang, command in run.DRIVERS.items()}


def build_control(out, lang, change, lanes=None, name=None):
    options = dict.fromkeys(change.split(), True)
    if "lanes" in options:
        options["lanes"] = lanes or LANES[lang]
    name = name or binary(lang, change)
    if "kernel" in options:
        (out / "kernel.c").write_text(assembly())
        build.run(["clang", "-O3", "-mcpu=native", "-c", "kernel.c", "-o", "kernel.o"], out)
    if lang == "simdjson":
        for header in ("lanes.h", "kernel.h"):
            (out / header).write_text((HERE / header).read_text())
        source = out / f"{name}.cpp"
        source.write_text(simdjson((out / "simdjson_bench.cpp").read_text(), **options))
        flags = build.FLAGS
        if "once" in options:
            flags = {**flags, "cxx": [*flags["cxx"], "-DSIMDJSON_UTF8VALIDATION=0"]}
        if "kernel" in options:
            flags = {**flags, "cxx": [*flags["cxx"], "kernel.o"]}
        build.build_simdjson(out, flags, source.name, name)
    elif lang == "rust":
        source = out / f"{name}.rs"
        source.write_text(rust((build.HERE / "stream.rs").read_text(), **options))
        flags = build.FLAGS
        if "kernel" in options:
            flags = {**flags, "rustflags": f"{flags['rustflags']} -C link-arg={out / 'kernel.o'}"}
        build.build_rust(out, flags=flags, source=source, name=name)
    elif lang == "blood":
        text = blood(build.blood_source((out / "main.blood").read_text()), **options)
        build.build_blood(out, text=text, name=name, native=out / "kernel.c" if "kernel" in options else None)
    else:
        folder = out / (name + "-source")
        folder.mkdir(exist_ok=True)
        source = out / f"{name}.vel"
        source.write_text(vela((build.HERE / build.vela_program()).read_text(), **options))
        build.build_vela(folder, source, name=out / name)


def search(out, widths, trials):
    """Measure every lane width of every rival in alternating turns."""
    commands = {}
    for lang in LANES:
        for n in widths:
            name = f"{lang}-lanes{n}"
            build_control(out, lang, "lanes", n, name)
            commands[name] = [out / name, *run.DRIVERS[lang][1:]]
    rows = variants.compare(out, commands, run.ROWS, trials)
    report = {}
    for lang in LANES:
        part = {file: {n: cycles[f"{lang}-lanes{n}"] for n in widths} for file, cycles in rows.items()}
        order, score, medians = variants.ranking(part)
        report[lang] = {"order": order, "relative": score, "cycles": part}
        for file in part:
            print(f"{lang:9} {file:18}" + "".join(f"  {n} lanes {medians[file][n] / 1e6:7.1f}" for n in widths))
        print(f"{lang:9} {'fastest first':18}  " + ", ".join(f"{n} ({score[n]:.4f})" for n in order), flush=True)
    return report


def table(out, files, turns, save, wanted=(), extra=(), hold=4):
    """Measure the plain programs and every control together.

    All programs of one file run back to back under one lock, in an order that
    changes from turn to turn, so a busy machine slows them alike. The report
    is saved after every step and keeps each sample.
    """
    programs = {lang: (command, True) for lang, command in run.DRIVERS.items()}
    if (out / "vela-stream").exists():
        programs["vela-stream"] = (["vela-stream"], True)
    for name, changes in CONTROLS.items():
        for lang, change in changes.items():
            exe = binary(lang, change)
            programs[exe] = ([exe, *run.DRIVERS[lang][1:]], "parse" not in change)
    if wanted:
        programs = {name: programs[name] for name in wanted}
    for name in extra:
        programs[name] = ([name], "-parse" not in name)
    want = {(file, hashing): run.expected((out / file).read_bytes(), passes, hashing)
            for file, passes in files.items() for hashing in (True, False)}
    labels = list(programs)
    report = run.describe(out, {name: command for name, (command, _) in programs.items()}, turns, files)
    # Take the rows of a Latin square in turn, evenly spaced if there are more
    # rows than turns. With as many turns as rows, every program runs equally
    # often in every place.
    square = run.orders(labels, len(labels) * (1 + len(labels) % 2))
    step = max(1, len(square) / turns)
    report["order"] = [square[int(turn * step) % len(square)] for turn in range(turns)]
    report["hashing"] = {name: hashing for name, (_, hashing) in programs.items()}
    samples = {file: {name: {key: [] for key in run.counters.KEYS} for name in labels} for file in files}
    loads, starts = {file: [] for file in files}, {file: [] for file in files}
    for turn, file in lock.turns([(turn, file) for turn in range(turns) for file in files], hold):
        loads[file].append(os.getloadavg()[0])
        starts[file].append(run.now())
        for name in report["order"][turn]:
            command, hashing = programs[name]
            command = [out / command[0], *command[1:], out / file, str(files[file])]
            for key, value in run.execute(command, want[file, hashing], True).items():
                samples[file][name][key].append(value)
        if turn:
            # An interrupted run keeps its complete turns.
            report["rows"] = {f: {"passes": files[f], "bytes": (out / f).stat().st_size,
                                  "stdout": want[f, True].decode("ascii"), **run.summary(samples[f], loads[f], starts[f])}
                              for f in files if loads[f]}
            save.write_text(json.dumps(report, indent=1) + "\n")
    for file, row in report["rows"].items():
        run.show(file, row)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path, help="a finished build directory")
    ap.add_argument("controls", nargs="*", default=list(CONTROLS), help=", ".join(CONTROLS))
    ap.add_argument("--json", type=Path, help="measure and write one report with every control")
    ap.add_argument("--repeat", type=int, default=12)
    ap.add_argument("--extended", action="store_true")
    ap.add_argument("--search", action="store_true", help="measure 4, 6 and 8 lanes for each rival instead")
    ap.add_argument("--table", action="store_true", help="measure all programs in the same turns, saved in --json")
    ap.add_argument("--only", help="comma-separated programs for --table, such as vela,blood,blood-kernel")
    ap.add_argument("--numbers", action="store_true", help="measure the four public programs on the generated number files")
    ap.add_argument("--files", help="comma-separated documents to measure, such as canada.json")
    ap.add_argument("--extra", nargs="+", default=(), help="other Vela builds in the directory to add to --table")
    ap.add_argument("--no-build", action="store_true", help="reuse the control binaries")
    args = ap.parse_args()
    if not build.APPLE:
        ap.error("the controls are built for Apple Silicon")
    if args.json and args.json.exists():
        ap.error("use a fresh report path")
    unknown = set(args.controls) - CONTROLS.keys()
    if unknown:
        ap.error("unknown control " + ", ".join(sorted(unknown)))
    out = args.out.resolve()
    if args.search:
        found = search(out, (4, 6, 8), args.repeat)
        if args.json:
            args.json.write_text(json.dumps(found, indent=2) + "\n")
        raise SystemExit
    if not args.no_build:
        for lang, change in dict.fromkeys(pair for c in args.controls for pair in CONTROLS[c].items()):
            build_control(out, lang, change)
    files = {**corpora.extended(out), **corpora.mixed(out)} if args.extended else run.ROWS
    wanted = args.only.split(",") if args.only else ()
    if args.numbers:
        # There is next to no text here, so the controls for hashing and UTF-8
        # say nothing. Slow cells also have to fit into one short lock hold.
        files = corpora.numbers(out)
        wanted = wanted or list(run.DRIVERS)
    if args.files:
        files = {name: files[name] for name in args.files.split(",")}
    if args.table:
        if not args.json:
            ap.error("--table needs --json")
        if args.repeat < 2:
            ap.error("--table needs at least two turns")
        table(out, files, args.repeat, args.json, wanted, args.extra, 1 if args.numbers else 4)
        raise SystemExit
    report = {}
    for name in args.controls:
        print(f"\n## {name}", flush=True)
        report[name] = run.check(out, drivers(name), args.repeat if args.json else 0, files, hashing=not name.startswith("parse"))
    if args.json:
        with args.json.open("x") as f:
            json.dump(report, f, indent=2)
            f.write("\n")
