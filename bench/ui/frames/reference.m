// Independent full-line reference. Input is newline-separated UTF-8.
#import <Foundation/Foundation.h>
#import <CoreText/CoreText.h>

int main(void) {
    @autoreleasepool {
        CTFontRef font = CTFontCreateWithName(CFSTR("Arial"),20,NULL);
        NSURL *url = CFBridgingRelease(CTFontCopyAttribute(font,kCTFontURLAttribute));
        if (![[NSData dataWithContentsOfURL:url] isEqualToData:[NSData dataWithContentsOfFile:@"Arial.ttf"]]) return 2;
        NSDictionary *attrs = @{(__bridge NSString *)kCTFontAttributeName:(__bridge id)font};
        char buf[1024];
        while (fgets(buf,sizeof buf,stdin)) @autoreleasepool {
            size_t n = strlen(buf);
            if (!n || buf[n-1]!='\n') return 3;
            buf[n-1] = 0;
            NSAttributedString *input = [[NSAttributedString alloc] initWithString:@(buf) attributes:attrs];
            CTLineRef line = CTLineCreateWithAttributedString((__bridge CFAttributedStringRef)input);
            if (!line) return 4;
            for (id part in (__bridge NSArray *)CTLineGetGlyphRuns(line)) {
                CTRunRef run = (__bridge CTRunRef)part;
                CTFontRef actual = CFDictionaryGetValue(CTRunGetAttributes(run),kCTFontAttributeName);
                if (!actual || !CFEqual(font,actual)) return 5;
                for (CFIndex j=0; j<CTRunGetGlyphCount(run); j++) {
                    CGGlyph glyph;
                    CGPoint xy;
                    CTRunGetGlyphs(run,CFRangeMake(j,1),&glyph);
                    CTRunGetPositions(run,CFRangeMake(j,1),&xy);
                    if (!glyph) return 6;
                    printf("GL %u %.9f %.9f\n",glyph,xy.x,-xy.y);
                }
            }
            puts("END");
            CFRelease(line);
        }
        CFRelease(font);
    }
}
