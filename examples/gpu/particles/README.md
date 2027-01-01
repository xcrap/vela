# Particles

Three simulations written as ordinary Vela loops over one array per coordinate. [particles.vel](particles.vel) holds the loops, [scene.vel](scene.vel) the starting states, checksums and pictures.

| Name | Work in each step |
| --- | --- |
| `drift` | Independent particles with gravity, quadratic drag in steady wind and walls that return half of the speed. Six `f32[]` arrays are updated in place. |
| `bodies` | Every body attracts every other one. The accelerations go to separate arrays, then a second loop moves the bodies. |
| `tumble` | Independent particles in fixed-point `u32` arithmetic. No result depends on rounding. |

Run these commands from the repository root. Without arguments, the program runs a small case of each simulation.

```sh
./vela run examples/gpu/particles/main.vel
./vela run examples/gpu/particles/main.vel --with-gpu
./vela run examples/gpu/particles/main.vel -- drift 200000 60 .build/drift.ppm
./vela run examples/gpu/particles/main.vel --with-gpu -- bodies 16384 300 .build/bodies.ppm
sips -s format png .build/bodies.ppm --out .build/bodies.png
```

The arguments are a name, a particle count, a number of steps and an optional path for a picture of `drift` or `bodies`. The picture shows six moments of the run side by side. In the last example a square cloud of 16,384 bodies turns, breaks into threads and ends with four arms. It computes 80 billion pairs. That took 10 seconds on the GPU of a busy M4 Pro, and the ordinary build needs about a quarter of an hour, so start with fewer bodies if you leave out `--with-gpu`.

Each run prints a checksum over the exact bits of every position and speed. It is the same with and without `--with-gpu`.

## Speeds that fade away

Apple GPUs replace subnormal numbers, those closer to zero than about 1.2e-38, with zero. A CPU keeps them. A device loop that meets one has to be discarded and repeated on the CPU, so a simulation full of them pays for both.

Damping reaches that range sooner than one might expect. Code that multiplies a speed by 0.99 in each step gets there after about 8,700 steps, or two and a half minutes at 60 steps per second. The square of a speed gets there in half the time. Once one particle is affected, every later step is.

`drift` applies drag to the speed relative to the air, as rain or sand would feel it. Speeds then approach the wind and the falling speed instead of zero, and the smallest nonzero value in 20,000 steps of 1,000 particles is about 2.6e-12. Set both wind arguments to zero and the sideways speeds do fade. With this weak drag their squares become subnormal after more than 300,000 steps. The results stay correct on the CPU. If a simulation needs still air, set a speed to zero once it is too small to matter.

## Tests

[particles_test.py](particles_test.py) compares every word of every step with [a separate C calculation](oracle.c) for 0, 1, 2, 63, 64, 65 and a larger number of particles. It also counts subnormal values over long runs. Apple Clang is required.

```sh
python3 -B examples/gpu/particles/particles_test.py
```
