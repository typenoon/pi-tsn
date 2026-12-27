# pi-tsn

Install the [pi coding agent](https://github.com/earendil-works/pi) as a native program compiled with [tsn](https://github.com/typenoon/tsn). This independent, experimental distribution builds the unmodified CLI from the upstream npm package. The core CLI runs without Node.js.

**External JavaScript and TypeScript extensions are unsupported.** If you use extensions, keep upstream pi and install this build under a separate name.

## Install or update

[Installation guide on tsn.build](https://tsn.build/pi) · [Read the installer](https://tsn.build/pi.sh)

```sh
curl -fsSL https://tsn.build/pi.sh | sh
```

The installer chooses Linux x64, Linux arm64 (both require glibc 2.34 or newer for pi 1.12.0), or macOS Apple silicon. It needs a POSIX shell, curl, tar, gzip and either sha256sum or shasum. It checks the archive against the release's `SHA256SUMS`, then links `~/.local/bin/pi` to a versioned installation. No sudo or shell profile edits. If that directory is outside your PATH, use `~/.local/bin/pi --version` or add it to PATH.

An existing unrelated `pi` is never replaced. To try the native build alongside it, install as `pi-tsn` and start without extensions.

```sh
curl -fsSL https://tsn.build/pi.sh | PI_TSN_NAME=pi-tsn sh
~/.local/bin/pi-tsn --no-extensions
```

Both commands use pi's normal configuration by default. To keep profiles separate, set `PI_CODING_AGENT_DIR="$HOME/.pi-tsn/agent"` when running the native command. See the [upstream guide](https://github.com/earendil-works/pi/tree/main/packages/coding-agent) to set up a provider.

### Versions and rollback

Re-run the same install command to update. To inspect the script before running it, pin a release, or return to the previously active local version, use the following commands. Use the same `PI_TSN_NAME` and `PI_TSN_BIN_DIR` overrides each time if customized.

```sh
curl -fsSL https://tsn.build/pi.sh -o install.sh
less install.sh
sh install.sh v1.12.0
# After upgrading, switch back without a download.
sh install.sh --rollback
```

The default version is the [latest published build](https://github.com/typenoon/pi-tsn/releases/latest). Archives and their checksums come from the same GitHub release. The installer stores versions in `~/.local/share/pi-tsn/versions/` and checks both the launcher and native executable before switching. To uninstall, remove the managed link and remove that storage tree once no other aliases use it. Your pi settings and sessions live separately.

## Compatibility

Every published archive must match upstream version, help and HTML session export, discover a configured local model, install into a fresh home and complete a streaming conversation against a local test server.

For a local check of the built-in read and write tools, use `python3 tests/tools.py /absolute/path/to/pi`. It runs a loopback model and tests UTF-8 files in temporary directories. These checks do not cover every provider, interactive terminal, image tool or optional package.

**macOS stdin:** With tsn 0.7.0, redirecting a print-mode request from `/dev/null` can fail with `EINVAL`. If your automation needs an empty stdin, use an empty pipe, e.g. `printf '' | pi -p 'Hello'`.

The `--no-extensions` flag also disables built-in extensions. To retain just the built-in MCP client, use `pi --no-extensions -e builtin:mcp`. On Linux x64 this configuration passed initialization and tool discovery with a local stdio server.

pi loads external extensions at runtime with jiti, which needs Node's module constructor and runtime JavaScript evaluation. In tests with pi 1.12.0 and tsn 0.7.0 on Linux x64, discovery and explicit `-e` both found the files but failed before invoking any callback. This also affected plain JS without imports beyond Node built-ins. To reproduce, run `python3 tests/extensions.py /path/to/upstream/pi /path/to/native/pi` with absolute paths. This diagnostic intentionally returns failure for unsupported extensions.

## How releases work

[GitHub Actions](https://github.com/typenoon/pi-tsn/actions/workflows/release.yml) checks the stable npm `latest` version of [@earendil-works/pi-coding-agent](https://www.npmjs.com/package/@earendil-works/pi-coding-agent) on main pushes, on manual runs and every six hours. It skips versions already published or older than a published version. Multiple upstream updates between checks can result in only the newest being published.

Each runner verifies the pinned compiler in [scripts/tsn.json](scripts/tsn.json), installs the exact npm version with lifecycle scripts disabled and compiles its unbundled `dist/cli.js` entry with Forge. On macOS, the compiler uses BSD xargs with an increased replacement buffer for long build paths. The macOS executable is ad hoc signed after stripping and is not notarized. The package includes pi's resources, licenses, and a `BUILD.json` listing resolved npm versions and integrity values. No pi fork is needed. The publish job requires all three builds and their checks, then publishes the archives and SHA-256 manifest under the upstream version. A failed build leaves the previous release available.

To build locally, use Bash, Python 3.9+, Node.js 24 with npm, and a native C toolchain. Substitute your platform for `linux-x64`.

```sh
python3 tests/release.py
sh tests/install.sh
work=$(mktemp -d)
python3 scripts/release.py compiler linux-x64 "$work/tsn"
TSN_BIN="$work/tsn/bin/tsn" bash scripts/build.sh 1.12.0
sh tests/archive.sh 1.12.0 dist/pi-tsn-1.12.0-linux-x64.tar.gz
```

The website serves a reviewed copy of [install.sh](install.sh). New releases need no website change. When changing the installer, run `PI_TSN_DIR=/path/to/pi-tsn bash tools/sync-site.sh` in the [tsn checkout](https://github.com/typenoon/tsn) and include the updated script and any license changes in the site review.

The packaging scripts are MIT licensed. The upstream project and its dependencies retain their respective licenses.
