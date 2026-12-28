// Adapted from the BLAKE3 1.8.9 C provider's blake3_hash4_neon (CC0-1.0).
// Included only in the pinned, private blake3_neon.c translation unit.
// Interleave independent groups so the CPU can schedule useful SIMD work
// while waiting for the other group. Both use the upstream round_fn4.
static void blake3_hash8_neon(const uint8_t *const *inputs, size_t blocks,
                              const uint32_t key[8], uint64_t counter,
                              bool increment_counter, uint8_t flags,
                              uint8_t flags_start, uint8_t flags_end,
                              uint8_t *out) {
  uint32x4_t h_vecs[8] = {
      set1_128(key[0]), set1_128(key[1]), set1_128(key[2]), set1_128(key[3]),
      set1_128(key[4]), set1_128(key[5]), set1_128(key[6]), set1_128(key[7]),
  };
  uint32x4_t counter_low_vec, counter_high_vec;
  load_counters4(counter, increment_counter, &counter_low_vec,
                 &counter_high_vec);
  // Parent nodes reuse the supplied counter. Only chunks advance it.
  uint32x4_t h_vecs_second[8] = {
      set1_128(key[0]), set1_128(key[1]), set1_128(key[2]), set1_128(key[3]),
      set1_128(key[4]), set1_128(key[5]), set1_128(key[6]), set1_128(key[7]),
  };
  uint32x4_t counter_low_vec_second, counter_high_vec_second;
  load_counters4(counter + (increment_counter ? 4 : 0), increment_counter, &counter_low_vec_second,
                 &counter_high_vec_second);
  uint8_t block_flags = flags | flags_start;

  for (size_t block = 0; block < blocks; block++) {
    if (block + 1 == blocks) {
      block_flags |= flags_end;
    }
    uint32x4_t block_len_vec = set1_128(BLAKE3_BLOCK_LEN);
    uint32x4_t block_flags_vec = set1_128(block_flags);
    uint32x4_t msg_vecs[16];
    transpose_msg_vecs4(inputs, block * BLAKE3_BLOCK_LEN, msg_vecs);

    uint32x4_t v[16] = {
        h_vecs[0],       h_vecs[1],        h_vecs[2],       h_vecs[3],
        h_vecs[4],       h_vecs[5],        h_vecs[6],       h_vecs[7],
        set1_128(IV[0]), set1_128(IV[1]),  set1_128(IV[2]), set1_128(IV[3]),
        counter_low_vec, counter_high_vec, block_len_vec,   block_flags_vec,
    };
    uint32x4_t msg_vecs_second[16];
    transpose_msg_vecs4(inputs + 4, block * BLAKE3_BLOCK_LEN, msg_vecs_second);

    uint32x4_t v_second[16] = {
        h_vecs_second[0],       h_vecs_second[1],        h_vecs_second[2],       h_vecs_second[3],
        h_vecs_second[4],       h_vecs_second[5],        h_vecs_second[6],       h_vecs_second[7],
        set1_128(IV[0]), set1_128(IV[1]),  set1_128(IV[2]), set1_128(IV[3]),
        counter_low_vec_second, counter_high_vec_second, block_len_vec,   block_flags_vec,
    };
    // Alternate entire library calls. Keep the two states independent.
    round_fn4(v, msg_vecs, 0);
    round_fn4(v_second, msg_vecs_second, 0);
    round_fn4(v, msg_vecs, 1);
    round_fn4(v_second, msg_vecs_second, 1);
    round_fn4(v, msg_vecs, 2);
    round_fn4(v_second, msg_vecs_second, 2);
    round_fn4(v, msg_vecs, 3);
    round_fn4(v_second, msg_vecs_second, 3);
    round_fn4(v, msg_vecs, 4);
    round_fn4(v_second, msg_vecs_second, 4);
    round_fn4(v, msg_vecs, 5);
    round_fn4(v_second, msg_vecs_second, 5);
    round_fn4(v, msg_vecs, 6);
    round_fn4(v_second, msg_vecs_second, 6);
    h_vecs[0] = xor_128(v[0], v[8]);
    h_vecs[1] = xor_128(v[1], v[9]);
    h_vecs[2] = xor_128(v[2], v[10]);
    h_vecs[3] = xor_128(v[3], v[11]);
    h_vecs[4] = xor_128(v[4], v[12]);
    h_vecs[5] = xor_128(v[5], v[13]);
    h_vecs[6] = xor_128(v[6], v[14]);
    h_vecs[7] = xor_128(v[7], v[15]);

    h_vecs_second[0] = xor_128(v_second[0], v_second[8]);
    h_vecs_second[1] = xor_128(v_second[1], v_second[9]);
    h_vecs_second[2] = xor_128(v_second[2], v_second[10]);
    h_vecs_second[3] = xor_128(v_second[3], v_second[11]);
    h_vecs_second[4] = xor_128(v_second[4], v_second[12]);
    h_vecs_second[5] = xor_128(v_second[5], v_second[13]);
    h_vecs_second[6] = xor_128(v_second[6], v_second[14]);
    h_vecs_second[7] = xor_128(v_second[7], v_second[15]);

    block_flags = flags;
  }

  transpose_vecs_128(&h_vecs[0]);
  transpose_vecs_128(&h_vecs[4]);
  // The first four vecs now contain the first half of each output, and the
  // second four vecs contain the second half of each output.
  storeu_128(h_vecs[0], &out[0 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs[4], &out[1 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs[1], &out[2 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs[5], &out[3 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs[2], &out[4 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs[6], &out[5 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs[3], &out[6 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs[7], &out[7 * sizeof(uint32x4_t)]);
  transpose_vecs_128(&h_vecs_second[0]);
  transpose_vecs_128(&h_vecs_second[4]);
  // The first four vecs now contain the first half of each output, and the
  // second four vecs contain the second half of each output.
  storeu_128(h_vecs_second[0], &out[4 * BLAKE3_OUT_LEN + 0 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs_second[4], &out[4 * BLAKE3_OUT_LEN + 1 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs_second[1], &out[4 * BLAKE3_OUT_LEN + 2 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs_second[5], &out[4 * BLAKE3_OUT_LEN + 3 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs_second[2], &out[4 * BLAKE3_OUT_LEN + 4 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs_second[6], &out[4 * BLAKE3_OUT_LEN + 5 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs_second[3], &out[4 * BLAKE3_OUT_LEN + 6 * sizeof(uint32x4_t)]);
  storeu_128(h_vecs_second[7], &out[4 * BLAKE3_OUT_LEN + 7 * sizeof(uint32x4_t)]);
}
