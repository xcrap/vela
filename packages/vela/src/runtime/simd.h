#ifndef VX_SIMD_H
#define VX_SIMD_H

// Keep the checked vector kernels identical on both targets. SIMDe maps
// their NEON operations to the instructions enabled for the x86-64 build.
#if defined(__linux__) && defined(__x86_64__)
// SIMDe 0.8.2 computes the GFNI byte-shift mask with an overflowing
// signed shift. Its SSE2 implementation uses a defined integer mask.
#define SIMDE_X86_GFNI_NO_NATIVE
#define SIMDE_ENABLE_NATIVE_ALIASES
#include <simde/arm/neon.h>
#else
#include <arm_neon.h>
#endif

#endif
