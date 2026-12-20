#import <AppKit/AppKit.h>

// Draw the paths from website/mark.svg at each macOS icon resolution.
int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc != 2) return 1;
        for (NSNumber *points in @[@16,@32,@128,@256,@512]) {
            for (int scale = 1; scale <= 2; ++scale) {
                NSInteger size = points.integerValue * scale;
                NSBitmapImageRep *bitmap = [[NSBitmapImageRep alloc]
                    initWithBitmapDataPlanes:NULL pixelsWide:size pixelsHigh:size bitsPerSample:8
                    samplesPerPixel:4 hasAlpha:YES isPlanar:NO colorSpaceName:NSDeviceRGBColorSpace
                    bytesPerRow:0 bitsPerPixel:0];
                NSGraphicsContext.currentContext = [NSGraphicsContext graphicsContextWithBitmapImageRep:bitmap];
                CGContextRef ctx = NSGraphicsContext.currentContext.CGContext;
                CGContextTranslateCTM(ctx,0,size);
                CGContextScaleCTM(ctx,size/44.,-size/44.);
                CGContextTranslateCTM(ctx,4,4);
                CGContextSetRGBFillColor(ctx,.06,.07,.13,1);
                [[NSBezierPath bezierPathWithRoundedRect:NSMakeRect(0,0,36,36) xRadius:8 yRadius:8] fill];
                CGContextTranslateCTM(ctx,3,3);
                CGContextScaleCTM(ctx,30./36,30./36);
                CGContextSetLineWidth(ctx,4.4);
                CGContextSetLineCap(ctx,kCGLineCapRound);
                CGContextSetLineJoin(ctx,kCGLineJoinRound);
                CGPoint a[] = {{3,9},{9,9},{19,27},{25,27},{33,12}};
                CGPoint b[] = {{3,24},{9,24},{19,6},{25,6},{30,15}};
                CGContextSetRGBStrokeColor(ctx,.51,.39,1,1);
                CGContextAddLines(ctx,a,5);
                CGContextStrokePath(ctx);
                CGContextSetRGBStrokeColor(ctx,.71,.64,1,1);
                CGContextAddLines(ctx,b,5);
                CGContextStrokePath(ctx);
                NSString *file = [NSString stringWithFormat:@"%s/icon_%@x%@%@.png",
                    argv[1],points,points,scale==2 ? @"@2x" : @""];
                if (![[bitmap representationUsingType:NSBitmapImageFileTypePNG properties:@{}]
                    writeToFile:file atomically:YES]) return 1;
            }
        }
    }
    return 0;
}
