// Write JSON from strings, selected fields and a whole document. Every
// round reuses one output buffer. See README.md for the equal work rules.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <string_view>
#include <vector>
#include "simdjson.h"

using namespace simdjson;
using Builder = builder::string_builder;

[[noreturn]] static void stop(const char *message) {
    std::fprintf(stderr, "%s\n", message);
    std::exit(1);
}
static void check(error_code e) {
    if (e) stop(error_message(e));
}

// On-Demand checks only the tokens it reads. It skips the contents of
// other fields, so this does less work than the validating readers.
static void filter_ondemand(ondemand::parser &parser, const padded_string &text, Builder &out) {
    ondemand::document doc;
    ondemand::array rows;
    check(parser.iterate(text).get(doc));
    check(doc["rows"].get_array().get(rows));
    out.start_array();
    bool first = true;
    for (auto item : rows) {
        ondemand::object row;
        ondemand::value id, name, score;
        std::string_view a, b, c;
        uint64_t age;
        check(item.get_object().get(row));
        check(row.find_field("id").get(id));
        a = trim(id.raw_json_token());
        check(row.find_field("name").get(name));
        b = trim(name.raw_json_token());
        check(row.find_field("age").get(age));
        if (age < 60) continue;
        check(row.find_field("score").get(score));
        c = trim(score.raw_json_token());
        if (!first) out.append_comma();
        first = false;
        out.append_raw("{\"id\":");
        out.append_raw(a);
        out.append_raw(",\"name\":");
        out.append_raw(b);
        out.append_raw(",\"score\":");
        out.append_raw(c);
        out.end_object();
    }
    out.end_array();
}

// The DOM parser validates the whole document and decodes every string.
static void filter_dom(dom::parser &parser, const padded_string &text, Builder &out) {
    dom::element doc;
    dom::array rows;
    check(parser.parse(text).get(doc));
    check(doc["rows"].get(rows));
    out.start_array();
    bool first = true;
    for (dom::element row : rows) {
        uint64_t age, id;
        std::string_view name;
        double score;
        check(row["age"].get(age));
        if (age < 60) continue;
        check(row["id"].get(id));
        check(row["name"].get(name));
        check(row["score"].get(score));
        if (!first) out.append_comma();
        first = false;
        out.append_raw("{\"id\":");
        out.append(id);
        out.append_raw(",\"name\":");
        out.escape_and_append_with_quotes(name);
        out.append_raw(",\"score\":");
        out.append(score);
        out.end_object();
    }
    out.end_array();
}

int main(int argc, char **argv) {
    if (argc != 4) stop("usage: transform MODE FILE ROUNDS");
    std::string_view mode = argv[1];
    uint64_t rounds = std::strtoull(argv[3], nullptr, 10);
    padded_string text;
    check(padded_string::load(argv[2]).get(text));
    std::vector<std::string_view> strings;
    if (mode == "quote" || mode == "quote-loop") {
        std::string_view rest(text.data(), text.size());
        for (size_t end; (end = rest.find('\n')) != rest.npos; rest.remove_prefix(end + 1)) {
            strings.push_back(rest.substr(0, end));
        }
    }
    dom::parser dom;
    ondemand::parser parser;
    std::vector<char> plain(mode.substr(0, 6) == "minify" ? text.size() + SIMDJSON_PADDING : 0);
    size_t size = 0;
    Builder out;
    for (uint64_t i = 0; i < rounds; i++) {
        out.clear();
        if (mode == "quote") {
            // One capacity check for the whole array.
            out.append(strings);
        } else if (mode == "quote-loop") {
            out.start_array();
            for (size_t k = 0; k < strings.size(); k++) {
                if (k) out.append_comma();
                out.escape_and_append_with_quotes(strings[k]);
            }
            out.end_array();
        } else if (mode == "filter") {
            filter_dom(dom, text, out);
        } else if (mode == "filter-ondemand") {
            filter_ondemand(parser, text, out);
        } else if (mode == "minify") {
            // minify itself accepts invalid documents.
            dom::element doc;
            check(dom.parse(text).get(doc));
            check(minify(text.data(), text.size(), plain.data(), size));
        } else if (mode == "minify-unchecked") {
            check(minify(text.data(), text.size(), plain.data(), size));
        } else {
            stop("unknown mode");
        }
    }
    std::string_view result(plain.data(), size);
    if (plain.empty()) check(out.view().get(result));
    std::fwrite(result.data(), 1, result.size(), stdout);
    std::fputc('\n', stdout);
    return 0;
}
