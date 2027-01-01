// Collect decoded strings for kernel.c. simdjson decodes straight into this
// buffer through its public unescape call, so nothing is copied twice.
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <string_view>

extern "C" uint64_t control_fold(uint8_t *text, uint64_t size, const uint64_t *ends, uint64_t count);

struct Kernel {
    static constexpr size_t HEADER = 8, ROOM = 1 << 16, COUNT = 1024;
    uint8_t *text = nullptr;
    size_t used = 0, size = 0;
    uint64_t ends[COUNT];
    // Used only to unescape, which needs an allocated parser.
    simdjson::ondemand::parser decoder;

    // One string may be as long as the document.
    void reserve(size_t document) {
        text = static_cast<uint8_t *>(std::malloc(HEADER + ROOM + document + simdjson::SIMDJSON_PADDING));
        if (!text || decoder.allocate(64)) std::abort();
    }

    simdjson::error_code decode(simdjson::ondemand::raw_json_string raw, uint64_t &bytes, uint64_t &sum) {
        if (size >= ROOM || used == COUNT) flush(sum);
        uint8_t *to = text + HEADER + size;
        std::string_view s;
        auto err = decoder.unescape(raw, to).get(s);
        if (err) return err;
        bytes += s.size();
        ends[used++] = size += s.size();
        return simdjson::SUCCESS;
    }

    void flush(uint64_t &sum) {
        sum += control_fold(text, size, ends, used);
        used = size = 0;
    }
};
