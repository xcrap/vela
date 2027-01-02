# Images

Image operations written as ordinary Vela loops. [pixels.vel](pixels.vel) holds the loops, [picture.vel](picture.vel) reads sizes from the command line and writes pictures. An image is a `u32[]` with one element per pixel, red in the lowest byte and alpha in the highest.

| Function | Work for each pixel |
| --- | --- |
| `premultiply`, `grayscale`, `lumaPlane`, `adjust`, `over` | One pixel in, one out. `over` lays one image on another. |
| `blurRows`, `blurColumns` | A weighted sum along a row or a column. Both together blur an image. |
| `sobel`, `convolve` | Edges from 8 neighbors and any 5 by 5 weights. |
| `mandelbrot`, `testCard` | Pictures without an input. |
| `histogram` | Counts how often each level of red, green and blue occurs. |
| `recolor` | Replaces each level by its entry in a table. |

Run these commands from the repository root. Both programs accept a width, a height and an optional path for a picture.

```sh
./vela run examples/gpu/image/main.vel
./vela run examples/gpu/image/main.vel --with-gpu -- 1280 720 .build/card.ppm
./vela run examples/gpu/image/histogram.vel --with-gpu -- 1280 720 .build/stretched.ppm
sips -s format png .build/stretched.ppm --out .build/stretched.png
```

[main.vel](main.vel) runs the operations one after the other and prints a checksum after each. [histogram.vel](histogram.vel) starts from a pale picture, counts its levels and spreads the used range of each color over 0 to 255. Its file shows the pale picture above the result. The checksums are the same with and without `--with-gpu`.

## Counting

`histogram` counts the way one would write it for a CPU:

```vela
for p in pixels {
    r = u64(p & u32(255))
    bins[r] = bins[r] + u32(1)
}
```

Many pixels share a level, so iterations of this loop change the same element. That is allowed because the loop only adds to `bins` and never looks at it otherwise. The order of the additions then makes no difference. `u32` counters are large enough, since an array holds at most 16,777,215 pixels.

The two steps between the counters and the new picture, `levels` and `stretchCurve`, handle 256 values per color. They stay on the CPU unless `VELA_GPU=require` is set, because starting the device would take longer than the work.

Small pictures gain nothing from `--with-gpu`. At 640 by 480 the program is usually done before its shaders are compiled, and every loop runs on the CPU. Set `VELA_GPU_TRACE=1` to see where each loop ran.

## Tests

[image_test.py](image_test.py) compares every word of every result with [a separate C calculation](oracle.c). The images include empty ones, single rows and columns, sizes around powers of two and views that start inside an array. The counters are also tested with images of 1, 2, 12, 14 and 16 different pixels. On a Mac with a suitable GPU the test repeats everything on the device and fails if an operation did not run there. Apple Clang is required.

```sh
python3 -B examples/gpu/image/image_test.py
```
