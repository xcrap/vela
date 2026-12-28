// Row owners repeatedly exchange vectors of different capacities. Keep
// exact-size free lists only while at least one table is alive. All blocks
// remain normal malloc pointers, so growth via realloc is always valid.
// A child process gets private copies. Threads never share free lists.
enum { VX_SMALL_SIZES = 64, VX_WORD_SIZES = 256, VX_CACHE_BYTES = 128 * 1024 };
typedef struct {
    size_t owners, bytes;
    void *head[VX_SMALL_SIZES + VX_WORD_SIZES + 1];
} vx_vector_cache;
static _Thread_local vx_vector_cache vx_cache;

static inline unsigned vx_vector_bucket(size_t bytes) {
    if (bytes < sizeof(void *)) return 0;
    if (bytes <= VX_SMALL_SIZES) return (unsigned)bytes;
    if ((bytes & 7) || bytes > 8 * VX_WORD_SIZES) return 0;
    return VX_SMALL_SIZES + (unsigned)(bytes / 8);
}

static inline void *vx_vector_alloc(size_t bytes) {
    unsigned bucket = vx_vector_bucket(bytes);
    if (bucket) {
        void *block = vx_cache.head[bucket];
        if (block) {
            memcpy(&vx_cache.head[bucket], block, sizeof(void *));
            vx_cache.bytes -= bytes;
            return block;
        }
    }
    return malloc(bytes);
}

void vx_vector_drop(vx_vector *v, size_t stride) {
    if (!v->data) return;
    size_t bytes = stride * v->capacity;
    unsigned bucket = vx_vector_bucket(bytes);
    if (bucket && vx_cache.owners && bytes <= VX_CACHE_BYTES - vx_cache.bytes) {
        memcpy(v->data, &vx_cache.head[bucket], sizeof(void *));
        vx_cache.head[bucket] = v->data;
        vx_cache.bytes += bytes;
        return;
    }
    free(v->data);
}

static void vx_vector_cache_leave(void) {
    if (--vx_cache.owners || !vx_cache.bytes) return;
    for (unsigned i = 1; i <= VX_SMALL_SIZES + VX_WORD_SIZES; ++i) {
        while (vx_cache.head[i]) {
            void *p = vx_cache.head[i];
            memcpy(&vx_cache.head[i], p, sizeof(void *));
            free(p);
        }
    }
    vx_cache.bytes = 0;
}
