// Runtime for the resumable application targets. The caller supplies one
// NUL-free UTF-8 reply per read of @input. No ambient filesystem on the Web.
#include "vela.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <limits.h>
#define VX_PORTABLE
#define VX_STANDALONE_ADAPTER
#include "runtime/text.c"
#include "runtime/blob.c"
#include "runtime/dict.c"
#include "runtime/scan.c"

typedef uint64_t W;
#define PTR(x) ((void *)(uintptr_t)(x))
#define STR(x) ((const char *)(uintptr_t)(x))
#define WORD(x) ((W)(x))
typedef int (*Exec)(W *,W *);
static _Noreturn void trap(const char *why) {
    fprintf(stderr,"runtime error: %s\n",why);
    exit(70);
}
static double real(W x) { double f; memcpy(&f,&x,8); return f; }
static W bits(double f) { W x; memcpy(&x,&f,8); return x; }
static W signed_div(int64_t x,int64_t y,int rem) {
    if (!y) trap("division by zero");
    if (x==INT64_MIN && y==-1) return rem ? 0 : (W)x;
    return rem ? x%y : x/y;
}
static W to_signed(double f) {
    if (isnan(f)) return 0;
    return f>=0x1p63 ? INT64_MAX : f<=-0x1p63 ? INT64_MIN : (int64_t)f;
}
static W to_unsigned(double f) { return !(f>0) ? 0 : f>=0x1p64 ? UINT64_MAX : (W)f; }
static void *allocate(W count,W stride) {
    if (!stride || stride>PTRDIFF_MAX || count>PTRDIFF_MAX/stride) vx_oom();
    void *p=calloc(count?count:1,stride);
    if (!p) vx_oom();
    return p;
}
void vx_retain(const char *s) {
    W *p=(W *)s-2;
    if (*p==UINT64_MAX) vx_oom();
    if (*p) ++*p;
}
void vx_release(const char *s) {
    W *p=(W *)s-2;
    if (*p && !--*p) free(p);
}
static W vx_contains(const char *a,const char *b){return strstr(a,b)!=NULL;}
static W vx_text_less(const char *a,const char *b){return strcmp(a,b)<0;}
static W vx_equal(const char *a,const char *b){return a==b || !strcmp(a,b);}
static const char *vx_text(W n) {
    char text[24]; int len=snprintf(text,sizeof(text),"%llu",(unsigned long long)n);
    return vx_copy(text,len);
}
static const char *vx_i64_text(W n) {
    char text[24]; int len=snprintf(text,sizeof(text),"%lld",(long long)n);
    return vx_copy(text,len);
}
static const char *vx_f64_text(W n) {
    char text[64]; int len=snprintf(text,sizeof(text),"%.17g",real(n));
    return vx_copy(text,len);
}
static const char *join_words(const W *parts,W count,const char *sep) {
    if (!count) return VX_EMPTY;
    W total=0;
    for(W i=0;i<count;i++){
        total+=vx_len(STR(parts[i])) + (i?vx_len(sep):0);
        if (total>PTRDIFF_MAX-17) vx_oom();
    }
    char *result=vx_alloc(total),*next=result;
    for(W i=0;i<count;i++){
        if (i) {memcpy(next,sep,vx_len(sep));next+=vx_len(sep);}
        const char *part=STR(parts[i]);
        memcpy(next,part,vx_len(part));next+=vx_len(part);
    }
    return result;
}
static const char *vx_concat_many(const char *a,const char *b,const char *c,const char *d,
                                  const char *e,const char *f,const char *g,const char *h) {
    W parts[]={WORD(a),WORD(b),WORD(c),WORD(d),WORD(e),WORD(f),WORD(g),WORD(h)};
    W n=0;
    while(n<8 && parts[n]) ++n;
    return join_words(parts,n,VX_EMPTY);
}
static const char *vx_concat(const char *a,const char *b) {
    return join_words((W[]){WORD(a),WORD(b)},2,VX_EMPTY);
}
static const char *vx_append_num(const char *a,W n) {
    const char *b=vx_text(n),*c=vx_concat(a,b);
    vx_release(b);
    return c;
}
// Match the three-word header in lower/vectors.rs on *both* pointer widths.
typedef struct { W data,len,cap; } Vector;
static void vx_vector_reserve(Vector *v,W stride,W count) {
    if (stride!=8 && stride!=1) trap("invalid element size");
    W limit=PTRDIFF_MAX/stride;
    if (count>limit-v->len) vx_oom();
    W cap=v->len+count;
    if(cap<=v->cap) return;
    if(cap<8) cap=8;
    if(cap<v->cap*2 && v->cap<=limit/2) cap=v->cap*2;
    void *p=realloc(PTR(v->data),cap*stride);
    if (!p) vx_oom();
    v->data=WORD(p);v->cap=cap;
}
static void *vx_vector_extend(Vector *v,W stride,W count) {
    vx_vector_reserve(v,stride,count);
    W start=v->len;
    v->len+=count;
    return PTR(v->data+start*stride);
}
static void vec_push(Vector *v,W stride,W value) {
    void *slot=vx_vector_extend(v,stride,1);
    if(stride==1) *(uint8_t*)slot=value; else *(W*)slot=value;
}
static W vec_pop(Vector *v,W stride) {
    if(!v->len) trap("empty vector");
    W i=--v->len;
    return stride==1?((uint8_t*)PTR(v->data))[i]:((W*)PTR(v->data))[i];
}
static void vx_vector_drop(Vector *v,W stride) {free(PTR(v->data));}
static void vx_strings_clear(Vector *v) {
    while(v->len) vx_release(STR(vec_pop(v,8)));
}
static void vx_strings_free(Vector *v) {vx_strings_clear(v);vx_vector_drop(v,8);}
static const char *vx_strings_join(Vector *v,const char *sep){return join_words(PTR(v->data),v->len,sep);}
static void vx_strings_clone(Vector *dst,Vector *src) {
    for(W i=0;i<src->len;i++){
        W s=((W*)PTR(src->data))[i];
        vx_retain(STR(s));vec_push(dst,8,s);
    }
}
static void vx_append_bytes(Vector *v,const char *s) {
    if (vx_len(s)) memcpy(vx_vector_extend(v,1,vx_len(s)),s,vx_len(s));
}
typedef struct { W pc,capacity,*words; } Frame;
static Frame stack[1024];
static unsigned depth;
static Frame *enter(W size) {
    if (depth>=1024) trap("application stack exhausted");
    Frame *f=&stack[depth++];
    if (f->capacity<size) {
        free(f->words);
        f->words=allocate(size,8);
        f->capacity=size;
    }
    return f;
}
static const char *vx_arg(W i){return i==1?vx_copy("@input",6):VX_EMPTY;}
static int write_line(const char *s){int rc=puts(s);fflush(stdout);return rc;}
int resume_app(void);
#ifdef __wasm__
static char *pending;
char *provide_input(unsigned size) {
    if (pending || size>16777216) trap("invalid host input");
    return pending=vx_alloc(size);
}
#else
#include <io.h>
#include <fcntl.h>
int main(void) {
    _setmode(_fileno(stdin),_O_BINARY);
    _setmode(_fileno(stdout),_O_BINARY);
    return resume_app();
}
#endif
static int read_input(W *args,W *out) {
    vx_result result;
    if(strcmp(STR(args[0]),"@input")) result=vx_error("file unavailable");
    else {
#ifdef __wasm__
        if (!pending) return 1;
        char *data=pending;
        pending=NULL;
#else
        uint32_t size;
        if(fread(&size,1,4,stdin)!=4) exit(0);
        if(size>16777216) trap("invalid host input");
        char *data=vx_alloc(size);
        if(fread(data,1,size,stdin)!=size) trap("incomplete host input");
#endif
        if(vx_utf8(data,vx_len(data))) result=(vx_result){data,VX_EMPTY};
        else {vx_release(data);result=vx_error("invalid input text");}
    }
    out[0]=WORD(result.value);out[1]=WORD(result.error);
    return 0;
}
