// Shared by the Vela and Rust CLI drivers. A process runs one codec at a time.
// The callers own the borrowed byte spans and schedule every operation.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <jpeglib.h>
#include <libdeflate.h>
#include <webp/decode.h>

static struct libdeflate_compressor *encoder;
static struct libdeflate_decompressor *decoder;
static uint64_t mode;

void vx_ext_beginCodec(uint64_t op, uint8_t *out, uint64_t room) {
    mode = op;
    switch (op) {
    case 0:
        decoder = libdeflate_alloc_decompressor();
        if (!decoder) exit(3);
        break;
    case 1: case 6: case 9:
        encoder = libdeflate_alloc_compressor((int)op);
        if (!encoder) exit(3);
        break;
    case 10: case 11:
        break;
    default:
        exit(2);
    }
    memset(out, 1, room);
}

void vx_ext_closeCodec(void) {
    if (encoder) libdeflate_free_compressor(encoder);
    if (decoder) libdeflate_free_decompressor(decoder);
    encoder = NULL;
    decoder = NULL;
}

static uint64_t unpack_jpeg(const uint8_t *src, size_t n, uint8_t *dst, size_t cap) {
    struct jpeg_decompress_struct d;
    struct jpeg_error_mgr errors;
    d.err = jpeg_std_error(&errors);
    jpeg_create_decompress(&d);
    jpeg_mem_src(&d, src, n);
    if (jpeg_read_header(&d, TRUE) != JPEG_HEADER_OK) exit(3);
    d.out_color_space = JCS_EXT_RGBA;
    if (!jpeg_start_decompress(&d)) exit(3);
    uint64_t w = d.output_width, h = d.output_height;
    if (!w || !h || w > cap / 4 / h || d.output_components != 4) exit(3);
    while (d.output_scanline < h) {
        JSAMPROW row = dst + d.output_scanline * w * 4;
        if (jpeg_read_scanlines(&d, &row, 1) != 1) exit(3);
    }
    if (!jpeg_finish_decompress(&d) || errors.num_warnings) exit(3);
    jpeg_destroy_decompress(&d);
    return (w << 32) | h;
}

uint64_t vx_ext_transform(const uint8_t *src, uint64_t n, uint8_t *dst, uint64_t cap) {
    if (mode == 10) return unpack_jpeg(src, n, dst, cap);
    if (mode == 11) {
        int w, h;
        if (!WebPGetInfo(src, n, &w, &h) || w <= 0 || h <= 0 || (uint64_t)w > cap / 4 / h)
            exit(3);
        if (!WebPDecodeRGBAInto(src, n, dst, (size_t)w * h * 4, w * 4)) exit(3);
        return ((uint64_t)w << 32) | (uint64_t)h;
    }
    if (mode) {
        size_t used = libdeflate_zlib_compress(encoder, src, n, dst, cap);
        if (!used) exit(4);
        return used;
    }
    size_t written;
    if (libdeflate_zlib_decompress(decoder, src, n, dst, cap, &written) != LIBDEFLATE_SUCCESS)
        exit(6);
    return written;
}
