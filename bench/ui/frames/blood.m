// Expose the locked ui dependency's offscreen Metal API to the Blood driver.
#import "mac/ui_abi.h"
#include <stdio.h>
#include <stdlib.h>

static UiMetal *host;
static QuadInst items[769];
static unsigned count;
static unsigned char pixels[640*384*4];
static FILE *output;

void frame_init(void) {
    @autoreleasepool {
        host = ui_metal_create(NULL, 640, 384, 1, true);
        output = fopen("frames.bin", "wb");
        if (!output || !host) abort();
    }
}

void frame_add(uint64_t x, uint64_t y, uint64_t w, uint64_t h, uint64_t rgb) {
    if (count >= 769) abort();
    QuadInst *q = &items[count++];
    q->rect = (blood_f32x4){x,y,w,h};
    q->fill = (blood_f16x4){(rgb>>16)/255.f, ((rgb>>8)&255)/255.f, (rgb&255)/255.f, 1};
}

void frame_draw(void) {
    @autoreleasepool {
        if (count != 769) abort();
        ui_metal_render_frame(host,items,count,NULL,0,NULL,0,NULL,0,NULL,0,NULL,0,NULL,0,NULL,0,0,UI_METAL_FRAME_OFFSCREEN);
        if (ui_metal_read_pixels(host,pixels,sizeof pixels) != sizeof pixels) abort();
        count = 0;
    }
}

void frame_save(void) {
    if (fwrite(pixels,1,sizeof pixels,output) != sizeof pixels) abort();
}
void frame_end(void) {
    if (fclose(output)) abort();
    ui_metal_destroy(host);
}
