// Print the name of every Metal device and, after a tab, which requirements of
// docs/gpu.md it does not meet. Shares no code with the bridge on purpose.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

int main(void) { @autoreleasepool {
    NSOperatingSystemVersion needed = { 15, 0, 0 };
    bool current = [NSProcessInfo.processInfo isOperatingSystemAtLeastVersion:needed];
    for (id<MTLDevice> device in MTLCopyAllDevices()) {
        NSMutableArray *lacking = [NSMutableArray array];
        if (![device supportsFamily:MTLGPUFamilyApple7]) [lacking addObject:@"Apple7"];
        if (!current) [lacking addObject:@"macOS 15"];
        printf("%s\t%s\n", device.name.UTF8String, [lacking componentsJoinedByString:@" and "].UTF8String);
    }
} }
