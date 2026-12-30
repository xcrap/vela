# Build a macOS app

On Apple Silicon, `vela app` compiles a Vela entry point and packages its native executable in an ad hoc signed macOS application bundle. Install the Xcode Command Line Tools with `xcode-select --install` if needed.

From a checkout or unpacked Vela archive, try this example in a writable folder with no existing `Hello.app`.

```sh
./vela app examples/hello.vel --name Hello --id org.example.hello -o Hello.app
codesign --verify --strict Hello.app
./Hello.app/Contents/MacOS/Hello
```

The program prints `Hello, Vela!` in the terminal. The bundle runs the program you wrote. A command-line program opened from Finder has no terminal window for its output.

With an installed compiler, use `vela app` from your own project directory. Give the app a name, a reverse DNS identifier and a fresh output path ending in `.app`. The output directory’s parent must exist. The app displays the name from `--name`. Names containing only ASCII letters, digits, dots, underscores or hyphens also name the executable. For other names Vela uses `VelaApp` inside the bundle to keep the signed path stable. Read `CFBundleExecutable` from `Info.plist` to find the program.

## Include files

Repeat `--resource FILE` to include individual files.

```sh
vela app main.vel --name "Island Guide" --id org.example.islands \
  --resource map.png --resource labels.json -o "Island Guide.app"
```

The builder copies the file contents to `Contents/Resources/` under their original names. It rejects symlinks, directories and duplicate names. A program launched by Finder cannot assume that the current directory is the resources directory.

## Local signing

The builder creates `Contents/Info.plist` with `plutil`, signs with `codesign --sign -` and verifies the signature before publishing. Failed builds leave existing output untouched. Ad hoc signing is for local use. Distribution requires a separate signing and notarization process.
