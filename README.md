# setup-rattle

Have your Rattle code proved on every push, for free, in five lines.

```yaml
# .github/workflows/prove.yml
name: Prove
on: [push, pull_request]
permissions:
  contents: read
jobs:
  prove:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: rattle-foundation/setup-rattle@v1
      - uses: rattle-foundation/setup-rattle/prove@v1
```

The first step gets your code. The second installs a release of [Rattle](https://github.com/rattle-foundation/rattle) and checks it. The third runs `cargo-rattle prove` and puts the answer into the job summary: **Proved**, with the number of steps and the time, or the refusal with its counterexample first. A refusal turns the job red.

If you want a repository that has all this already, with a function to change, use [rattle-template](https://github.com/rattle-foundation/rattle-template).

## What `setup-rattle` does

It installs a release of Rattle, on `ubuntu-latest` or `windows-latest` (x86-64 only), and puts `cargo-rattle` and `rattle` on the path of the steps after it. Then `cargo-rattle prove` works.

1. It decides which package to get, and refuses what it does not know. The sha256 of every package that it knows is written in this action itself, in [`versions.tsv`](versions.tsv). A release that is not there is refused unless you give its sha256.
2. It downloads the package from the release page of `rattle-foundation/rattle`, or takes it from the cache.
3. It checks the sha256, every time, also for a cached file. A wrong sum stops the job before anything is unpacked.
4. It unpacks the package, checks that its `VERSION` is the one you asked for, starts `cargo-rattle --version`, and adds the folder to the path.
5. It says what it did: in the log, in the output `installed`, and in the job summary.

### Inputs

| Input | Default | |
|---|---|---|
| `version` | `0.1.0-preview.3` | The release, written like `0.1.0-preview.3`. Pin it. The default is the release that this version of the action was made for. |
| `sha256` | none | The sha256 of the archive. Needed only for a release that `versions.tsv` does not have. For one that it has, the sum must agree with the table, or the action stops. |
| `cache` | `false` | Keep the downloaded archive in GitHub's cache, by version. See [Cache](#cache) for why it is off. |
| `summary` | `true` | Write what was installed into the job summary. |

An input is never put into a shell command. It is passed in an environment variable and checked first: a version must look like a version, a sum like 64 hexadecimal digits.

### Outputs

| Output | |
|---|---|
| `installed` | One line, for example `Rattle 0.1.0-preview.3 (commit 5e4eded2ac55) for linux, sha256 4da9a5f0d677e3e6..., downloaded` |
| `version`, `commit` | What the package says it is. |
| `sha256` | The sum that the archive was checked against. |
| `path` | The folder that was put on the path. |
| `can-prove` | `true` on Ubuntu, `false` on Windows. |
| `cache-hit` | `true` if the archive came from the cache. |

### Windows cannot prove yet

The Windows package builds and runs Rattle programs, and it proves nothing: the compiler has no model of Windows yet. The action says so, in a warning on the run and a line in the job summary, and `can-prove` is `false`. It does not make the run red, because `cargo-rattle build` and `cargo-rattle run` work. `cargo-rattle prove` on Windows stops with an error of its own. Prove on Ubuntu.

macOS and ARM runners have no package. The action stops there and says so.

### Python

`cargo-rattle` is a Python script and needs Python 3.11 or newer. `ubuntu-latest`, `ubuntu-24.04` and `windows-latest` have it. `ubuntu-22.04` has Python 3.10, and the action stops there before it downloads anything, and says so. Put `actions/setup-python` before it if you need that runner.

## What `prove` does

`rattle-foundation/setup-rattle/prove` runs `cargo-rattle prove` in the folder of your package (`working-directory`, default `.`), and then reads what it printed.

- **Proved:** the summary says `Proved`, the steps and the seconds, and the compiler. The job is green only if the status is 0 and the word `Proved` is in the output. A silent zero is not a proof.
- **Refused:** the summary starts with the counterexample if the checker found one (`a = 2147483648, b = 2147483648`), then the function, the goal and the line, then everything that `prove` printed, folded. Each refused goal is also an annotation on its line in the pull request. The job is red.
- **Anything else** (a type error, no proof kit): the job is red, and the summary shows the log.

Outputs: `result` (`proved` or `not-proved`) and `seconds`.

The text that `prove` prints is read as the releases in `versions.tsv` print it. If a later release words it differently, the summary falls back to the log; it never says `Proved` for a run that did not.

If you prefer to write `run: cargo-rattle prove` yourself, do. The summary is a convenience.

## Cache

The archive is 643 MB for Linux in preview 1 (a `tar.xz` of about 310 MB from preview 2 on) and 53 to 65 MB for Windows. With `cache: true` the archive is kept in GitHub's cache, under a key made from the version and the sum, and a run that finds it does not download it again. A repository's cache holds 10 GB, and an entry that is not used for seven days is removed.

The cache is not trusted: the archive is checked against its sha256 after it is restored, as after a download, and a file that does not match is thrown away and fetched again. Only the archive is cached, never the unpacked files, because those cannot be checked quickly.

**It is off by default, because it did not make a run faster.** I measured it on `ubuntu-latest` and `windows-latest` with preview 1, on 23 December 2026. Seconds, from the log of each run:

| | Linux, 643 MB | Windows, 53 MB |
|---|---|---|
| Download from the release page, no cache | 4, 6, 18 (three runs) | 1 |
| Restore from the cache, then the sum check | 6 + 1, 9 + 1 (two runs) | 1 + 0 |
| Save to the cache, on the first run | 6 | 3 |
| Whole install step, no cache | 21, 22, 34 | 4 |
| Whole install step, cache hit | 16, 30 | 4 |

The numbers are few and they scatter: unpacking the same archive took 13 to 29 seconds, and that is most of the install. Restoring 612 MB from the cache took about as long as downloading it from GitHub, so the cache saves nothing on a hosted runner and uses up 612 MB of the 10 GB that a repository has, which other caches of yours may need. Preview 2's Linux archive is about half that size, so it gains even less. It can help a self-hosted runner with a slow connection to GitHub: set `cache: true`. I did not measure caching the unpacked folder: it cannot be checked quickly, and unpacking is the part that would be saved.

## What you are trusting

- **This action** pins GitHub's own actions (`actions/cache`) to full commits. It uses no other action, no Node bundle and no download except the release page of `rattle-foundation/rattle` over HTTPS.
- **The sum** is the one in `versions.tsv`, which you can read and which a maintainer of this action changes by a reviewed commit. It shows that the file is the one that was published. Nothing is signed yet, so it does not show who made it.
- **Rattle itself** is a preview. Its checker is not itself verified, and a contract can say too little. A green job says that the code meets its contracts. Read [the threat model](https://github.com/rattle-foundation/rattle/blob/main/rattle/docs/THREAT_MODEL.md) before you rely on it.
- **A pull request can change your workflow and your code.** Use the `pull_request` event and give the job no secrets, as in the example above. Do not use `pull_request_target` with this action.
- To pin the action itself, use a commit in place of `v1`: `rattle-foundation/setup-rattle@COMMIT # v1.0.0`.

## Other actions for Rattle

I read these before writing this one, learned from them, and took no code from them. They install builds of other versions of Rattle, and they are good choices if you build with Bazel or want Docker.

- [CS21B043/setup-rattle](https://github.com/CS21B043/setup-rattle) (Apache-2.0) installs a compiler bootstrapped from the sources of Anthropic's `anthropics/rattle` and pins its hashes inside the action. This action pins its sums in the action as well, for the same reason.
- [vibed-and-tested/setup-rattle](https://github.com/vibed-and-tested/setup-rattle) (MIT) installs a prebuilt compiler and can check files on every push, with a table in the run's page. The summary of this action came from the same wish: a red run should say what is wrong where you look first.
- [rattle-tools/rattle-toolchain](https://github.com/rattle-tools/rattle-toolchain) (Apache-2.0) is a Docker toolchain for CI.

What is different here: this action installs the releases of this project, on Linux and on Windows, runs `cargo-rattle prove` (no Bazel needed), and says plainly what a runner cannot prove.

## Develop

`tests/test_summary.py` tests the summary on logs of real runs: `python3 -I -m unittest discover -s tests`. `.github/workflows/test.yml` runs the action on both systems, proves a new package, breaks its contract and expects a refusal, and expects an unknown release to be refused. Lint it with `actionlint` and `zizmor .`.

To add a release: `python3 tools/add-release.py VERSION SHA256SUMS` takes the sums from the release's `SHA256SUMS` file. Check them against the release notes, run the tests, and only then change the default `version` in `action.yml`.

## License

Apache License 2.0, as Rattle itself. See `LICENSE` and `NOTICE`.
