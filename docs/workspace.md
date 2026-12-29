# Working across repositories

The [Vela workspace](https://github.com/xcrap/vela) owns the compiler, standard library, JSON, language tests, shared benchmark tools and results, and the website. Each of the [other packages](../packages/README.md) and [applications](../apps/README.md) has its own Git repository. The workspace records a specific commit for each in a Git submodule. The source paths and Vela import names stay the same.

## Get a working checkout

```sh
git clone --recurse-submodules https://github.com/xcrap/vela.git
cd vela
git submodule status
./vela run examples/islands/main.vel
```

If you cloned without submodules, run `git submodule update --init --recursive` at the root. The compiler embeds HTTP and UI sources and builds SQLite support. Use a recursive clone for development and CI. A source archive of the parent alone omits those repositories.

For an older checkout that predates the split, first check `git status --short`, including new files. Keep any local work in that checkout and use a separate recursive clone to bring it over to a package branch. Use `main` for current Vela development on each machine. Run the following in a clean checkout to pick up the compiler and its matching packages together.

```sh
./tools/update-main.sh
```

The command fetches `origin/main`, accepts only a fast-forward and checks out the pinned submodules. It stops on local changes or divergence. It never pushes work. Commit and push your work on one machine before updating the other. When changing a package, publish it on its own `main`, test the new revision in Vela and publish the parent pin too.

If the command is missing in an older clean checkout, switch to `main` first and update it manually.

```sh
git switch main
git pull --ff-only origin main
git submodule update --init --recursive
```

A leading minus in `git submodule status` means the checkout is missing. A plus means the local commit differs from the recorded pin. Inspect work in each repository before updating it. Use `git -C packages/vela-web status` to see individual Web changes.

## Make a package change

Start a branch at the pinned revision. Run the package checks from the workspace root.

```sh
git -C packages/vela-web switch -c improve-routing
python3 -B packages/vela-web/ci.py --portable-only
git -C packages/vela-web status
```

Commit reviewed files inside the package and push that branch to the package repository. Once it is merged, fetch its main branch and check out the tested commit. Update the parent only after the package commit is available to other users.

```sh
git -C packages/vela-web fetch origin main
git -C packages/vela-web switch --detach FETCH_HEAD
git diff --submodule=log -- packages/vela-web
./vela test
git add packages/vela-web
git diff --cached --submodule=log
```

Commit the new pin alongside any matching compiler or website changes. Keep shared benchmark inputs, reports and documentation in this repository. Leave package-specific tests and application code in their respective repositories. A parent commit records only the package commit ID, so uncommitted package files stay local.
