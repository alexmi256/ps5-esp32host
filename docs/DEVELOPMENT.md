# Development and release guide

Technical reference for building, pinning, validating and publishing the
ESP32-S3 PS5 host. For end-user flashing and connection steps see
[FLASHING.md](../firmware/esp32s3/FLASHING.md); for device-side payload flow
details see [PAYLOAD-DELIVERY.md](PAYLOAD-DELIVERY.md).

## Repository layout

- `src/`, `offsets/`, `index.html` — Relapse site served by the board.
- `payloads/` — committed `hello_world.elf` diagnostic payload and the
  generated `payloads.lock.json` pin record.
- `elnino/` — pinned upstream [BreadJS/elnino](https://github.com/BreadJS/elnino)
  git submodule; never edited by this repository.
- `firmware/esp32s3/` — ESP-IDF v5.4.2 project, staging/build tools, tests,
  ElNino overlay and packaged flashing guide.
- `tools/` — repository-level check gate and doc-version sync helper.
- `.github/workflows/` — firmware build/publish and scheduled upstream updater.

Generated site files, certificates, SDK config, build output and packages are
Git-ignored.

## Local tooling with `just`

The root [`justfile`](../justfile) wraps common commands with
[`just`](https://github.com/casey/just). `just` is optional; `bash tools/check.sh`
and CI remain standalone and do not require it. Run `just` or `just --list`
from the repository root.

| Recipe | What it does |
| --- | --- |
| `just check` | Run `bash tools/check.sh` (C tests, Python syntax checks, unit tests, doc-version check). |
| `just check-updates` | Report newer upstream ElNino/ElKerninoStuff/ShadowMountPlus updates as three `<Package>: True/False` lines. |
| `just payloads [args]` | Refresh bundled payload ELFs and `payloads/payloads.lock.json` via `payloads.py`, then sync the README bundled-versions block. Optional tag flags are passed through. |
| `just update` | Advance the `elnino` submodule to upstream `main`, refresh payload pins and sync README versions in the working tree (no commit/push). |
| `just build [variant]` | Run `check`, refresh payloads and README versions, `prepare.py`, ESP-IDF target/build, `package.py` and `verify_package.py` for `full` (default) or `noshadowmount`. |
| `just release [kstuff] [shadowmountplus] [force] [--no-wait]` | Dispatch **Build ESP32-S3 firmware** with `publish=true` via `gh`/`GITHUB_TOKEN`, print the run URL and wait unless `--no-wait` is given. No local ESP-IDF needed; CI publishes both variants atomically. |
| `just clean` | Remove local build, staging, dist and generated lock artifacts. |
| `just flash [port] [baud]` | Flash `firmware/esp32s3/dist` using its bundled `flash.py` (defaults `/dev/ttyACM0`, `460800`). |

`just build` requires the ESP-IDF v5.4.2 environment: either `idf.py` on `PATH`
or `IDF_PATH` pointing at an ESP-IDF checkout with `export.sh`. It fails with a
clear error when the toolchain is unavailable rather than skipping the build.
`check-updates` and `payloads`/`update` use `GITHUB_TOKEN` or `GH_TOKEN` when
set, fall back to `gh auth token` if `gh` is available, and otherwise use the
unauthenticated public GitHub API.

## Check gate and tests

Run from the repository root:

```bash
bash tools/check.sh
```

The gate compiles and runs the standalone DNS parser and payload relay helper
tests, syntax-checks Python tools, runs the Python unit tests (including
workflow/packaging/update-script coverage), and runs
`python3 firmware/esp32s3/tools/update_doc_versions.py --check` so a stale README bundled
versions block fails CI.

The C tests can also be run individually without a board:

```bash
cc -std=c11 -Wall -Wextra -Werror \
    firmware/esp32s3/main/dns.c firmware/esp32s3/tests/test_dns.c \
    -I firmware/esp32s3/main -o /tmp/test-ps5-dns
/tmp/test-ps5-dns
cc -std=c11 -Wall -Wextra -Werror \
    firmware/esp32s3/main/payload_relay.c firmware/esp32s3/tests/test_payload_relay.c \
    -I firmware/esp32s3/main -o /tmp/test-ps5-payload-relay
/tmp/test-ps5-payload-relay
```

A successful build or unit-test run cannot verify Wi-Fi range, power, TLS
acceptance by a particular PS5 firmware or exploit success; test on hardware.

## Source build (ESP-IDF)

Clone the whole repository with submodules; the firmware uses the root `src`,
`offsets`, `payloads` and `elnino` folders:

```bash
git clone --recursive https://github.com/alexmi256/ps5-esp32host.git
# or, in an existing clone:
git submodule update --init --recursive
```

Install the official
[ESP-IDF v5.4.2 toolchain](https://docs.espressif.com/projects/esp-idf/en/v5.4.2/esp32s3/get-started/index.html)
and source its environment (`export.sh`). Then either use `just build` or run
the steps manually:

```bash
bash tools/check.sh
cd firmware/esp32s3
python3 tools/payloads.py
python3 tools/update_doc_versions.py
python3 tools/prepare.py
idf.py set-target esp32s3
idf.py menuconfig        # optional: SSID/password/channel under "PS5 offline host"
idf.py build
python3 tools/package.py
python3 tools/verify_package.py
```

Add `--variant noshadowmount` to `prepare.py`, `package.py` and
`verify_package.py` for the optional no-ShadowMountPlus image (default `full`
keeps ShadowMountPlus). `tools/package.py` also accepts an out-of-tree build
directory. The default config targets 16 MB QIO flash and 8 MB octal PSRAM with
the partition layout in `firmware/esp32s3/partitions.csv`:

| Partition | Offset | Size |
| --- | --- | --- |
| NVS | 0x9000 | 24 KiB |
| PHY | 0xf000 | 4 KiB |
| Application | 0x10000 | 3 MiB |
| Read-only site (SPIFFS) | 0x310000 | 12.94 MiB |

SPIFFS uses 128-byte filename fields for nested site paths. HTTP and HTTPS use
different control ports so they can run together. DHCP starts with the AP
network interface and logs each assigned IP. The merged image and ZIP are
written under `firmware/esp32s3/dist/`; `idf.py -p COM5 flash monitor` also
works for direct development flashing because the SPIFFS image is included.

## Locks, staging and the SPIFFS budget

`firmware/esp32s3/tools/payloads.py` resolves one release per bundled payload
(explicit tag or newest allowed release), downloads and verifies the ELF, and
records tag, asset, size and SHA-256 in `payloads/payloads.lock.json`. Pass
`--kstuff <tag>` or `--shadowmountplus <tag>` to pin a specific release
(ShadowMountPlus prerelease betas are included by default; kstuff stays
stable-only). Set `GITHUB_TOKEN` to avoid API rate limits. `prepare.py` refuses
to stage a payload that disagrees with the lock; the lock is copied into each
release package so an image can be traced to its exact upstream versions.
`hello_world.elf` is committed directly and built from `ps5-payload-sdk`
`samples/hello_world` (GPL-3.0); it sends a `Hello, world!` notification and is
kept for manual diagnostics only.

`firmware/esp32s3/tools/prepare.py` writes the generated TLS identity using the
`cryptography` module in the ESP-IDF Python environment, copies `index.html`,
`src`, `offsets`, the Relapse files (`elfldr-ps5-1360.elf`,
`kexp_2026_05_25.bin`, `hello_world.elf`, `kstuff.elf`, and in the full variant
`shadowmountplus.elf`), and stages only the ElNino runtime subset under
`site/elnino/`. For ElNino it:

- strips the project logo line from `elnino/index.html`;
- omits `project-logo.png`, `README.md`, `LICENSE`,
  `payloads/pldmgr_v0.6.6.elf`, local host helpers (`tools/host.js`, `start.sh`,
  `certs/localhost.pem`), debug boot duplicates (`src/native/boot.js`,
  `src/native/boot.original.js`) and the PoC payload (`src/poc/payload.js`);
- stages `elnino-overlay/payload-sender.js` as `elnino/src/payload-sender.js`
  and patches only the staged `elnino/src/main.js` to load it after
  `src/userland.js`, call `elnino_send_payloads()` after jailbreak success, and
  then `return;` before upstream's online Payload Manager autoload block;
- fails loudly if any expected upstream anchor (including the pldmgr autoload
  URL line) disappears, so upstream layout changes are reviewed rather than
  silently mis-staged;
- records the submodule commit, hashes of all 29 staged ElNino files (28
  upstream runtime files plus the overlay) and the `overlay_files` list in
  `elnino.lock.json`. `payloads.py` writes the same commit as `elnino_commit`
  in `payloads/payloads.lock.json`.

Both lock files are packaged with each release. The release tag ends in
`-elnino-<short-sha>` so the ElNino revision is part of the release identity.
`verify_package.py` checks manifest, lock and staged-file hash agreement and
enforces the required/excluded ElNino path lists (including the overlay).

The static site, pruned ElNino files and payloads share the 12.94 MiB read-only
`web` SPIFFS partition. `prepare.py` and `payloads.py` both refuse to build past
**70 %** of that partition. Staging prints the current staged file count, byte
size and percentage of budget; the lock records `site_partition_bytes`,
`static_bytes` and `payload_bytes`. Moving past the full limit means shrinking
a payload, dropping one, or changing `partitions.csv` and the app partition
size together.

## Dual-variant builds and the publish workflow

Every published full release automatically includes both the full image and a
**no-ShadowMountPlus** variant built from the same commit and payload pins:

- `ps5-host-n16r8.zip`, `ps5-host-n16r8.bin`, `SHA256SUMS`
- `ps5-host-n16r8-noshadowmount.zip`, `ps5-host-n16r8-noshadowmount.bin`,
  `SHA256SUMS-noshadowmount`

The `noshadowmount` variant omits `payloads/shadowmountplus.elf` from the
staged site, manifest, package lock and image, and patches the staged ElNino
overlay's `ELNINO_AUTO_PAYLOADS` list to `['kstuff.elf']` so ElNino auto-sends
only kstuff. Its packaged `payloads.lock.json` drops ShadowMountPlus and
recomputes `payload_bytes` for kstuff only while keeping `static_bytes` and the
ElNino commit. Both variants use standard `ps5-host-n16r8.*` filenames locally;
the release workflow renames the variant assets. A variant-only build is
available from **Actions → Build ESP32-S3 firmware → Run workflow** with
`variant=noshadowmount` and `publish=false` (publishing a non-full variant is
refused), or locally with `--variant noshadowmount` on `prepare.py`,
`package.py` and `verify_package.py`.

`.github/workflows/build-firmware.yml` runs the whole cycle in the
`espressif/idf:v5.4.2` container: unit tests, payload resolution/download,
staging, build, packaging and package verification, then uploads `dist/` as a
workflow artifact.

Open **Actions → Build ESP32-S3 firmware → Run workflow** to build/publish:
leave both tag fields empty to resolve each project's newest allowed release
(including ShadowMountPlus prerelease betas), or fill a tag to pin/roll back
that payload. Re-running an already-published payload set is a no-op unless
**force** is checked. The workflow builds and verifies the full variant and the
no-ShadowMountPlus variant in the same job and publishes both asset sets in one
release whose tag names the payload set and ElNino short commit:

```text
esp32-n16r8-kstuff-ng-<kstuff-tag>-shadowmountplus-<shadowmountplus-tag>-elnino-<short-sha>
```

From a checkout, `just release` dispatches the same workflow with `gh`
(authenticated or with `GITHUB_TOKEN`/`GH_TOKEN`) and waits for completion unless
`--no-wait` is passed.

Pushes to `main` also run **Build ESP32-S3 firmware** automatically. A push
build reads the kstuff and ShadowMountPlus tags from the committed
`payloads/payloads.lock.json`, passes them explicitly to `payloads.py`, and
fails if downloaded payload metadata or the computed release tag drifts from
that lock; it never resolves "newest" upstream releases. It builds both
variants and publishes the computed release tag only if it does not already
exist; an existing tag is a notice/no-op (push never forces or overwrites a
release). Pull requests and manual dispatches with `publish=false` never
publish, and `variant=noshadowmount` cannot publish. Merging an automated
pin-update PR (or updating pins manually on `main`) therefore releases the new
firmware without a separate manual dispatch.

## Automated updates and releases

[`check-updates.yml`](../.github/workflows/check-updates.yml) runs daily at
**06:17 UTC** and can be started manually from **Actions → Check upstream
updates → Run workflow** (or with `gh workflow run check-updates.yml --ref main`).
It uses the repository's `GITHUB_TOKEN` with `contents: write`,
`pull-requests: write` and `actions: write`; no PAT or extra secrets are
required. The repository's Actions settings must allow GitHub Actions to create
and approve pull requests for the built-in token to open and merge the update
PR.

1. Checkout `main` with the `elnino` submodule and run
   `python3 firmware/esp32s3/tools/check_updates.py` with `GITHUB_TOKEN`.
2. If ElNino, ElKerninoStuff and ShadowMountPlus all report `False`, write a
   notice and step summary and exit without creating a branch, PR or build.
3. If any package reports `True`, advance `elnino` to upstream `main`, run
   `firmware/esp32s3/tools/payloads.py` to pin the newest usable releases in
   `payloads/payloads.lock.json`, run `python3 firmware/esp32s3/tools/update_doc_versions.py`
   to sync the README bundled-versions block, re-run `check_updates.py` and
   assert all three are now `False`, then run `bash tools/check.sh`.
4. Commit the tracked pin and README changes (`payloads/payloads.lock.json`,
   `README.md` and the `elnino` gitlink) to the reusable
   `automation/upstream-updates` branch, push it, and open or update a PR to
   `main` with the before/after versions and the expected release tag.
5. Before merging, wait for the PR's `pull_request` checks when any are
   reported: poll `gh pr checks` for up to 45 seconds to discover them, then
   wait up to 20 minutes for all reported checks to finish. If checks fail or
   time out, the PR stays open, the job fails and no merge or publish happens.
   If no checks appear (for example `GITHUB_TOKEN`-created PRs may not trigger
   `pull_request` CI), proceed without waiting. `bash tools/check.sh` still ran
   locally before the PR was opened, and the wait also avoids deleting the
   automation branch while a `pull_request` run is starting.
6. Attempt to squash-merge the PR with `GITHUB_TOKEN` only after checks pass
   or none are reported. If merge fails (branch protection, conflict, and so
   on), the PR stays open, the job fails and no publish build is dispatched;
   merging that PR manually as a human triggers the release-on-push path
   instead.
7. After a successful auto-merge, explicitly dispatch **Build ESP32-S3
   firmware** on `main` with `publish=true` and the merged lock tags pinned,
   because PRs/commits created with `GITHUB_TOKEN` do not trigger
   `pull_request` or `push` workflows. The dispatched run builds both variants
   and publishes once for the computed tag.

The updater is idempotent: a day with no upstream updates does nothing, and a
build whose release tag already exists no-ops at the publish step without
creating a duplicate release. `README.md`'s bundled versions are synced from
`payloads/payloads.lock.json` by `firmware/esp32s3/tools/update_doc_versions.py`, and the check
gate fails if the block is stale.

`just check-updates` prints exactly three lines on stdout (diagnostics go to
stderr; API, network or lock errors exit nonzero instead of reporting `False`):

```text
ElNino: False
ElKerninoStuff: False
ShadowMountPlus: False
```

- **ElNino** compares `elnino_commit` in `payloads/payloads.lock.json` (falling
  back to the `elnino` submodule gitlink) with the latest `BreadJS/elnino`
  `main` commit. `True` means the hashes differ.
- **ElKerninoStuff** compares the locked `kstuff.elf` tag with the newest usable
  stable release of `Fenix46/kstuff-ng-14.xx`, using the same specs, asset
  checks and release policy as `payloads.py`.
- **ShadowMountPlus** compares the locked `shadowmountplus.elf` tag with the
  newest usable release of `drakmor/ShadowMountPlus`, including prerelease
  betas and ordered by publish time, skipping drafts and asset-less releases.

Manual local equivalents remain available through `just`: `just check-updates`
reports availability, `just update` advances the `elnino` working tree and
refreshes the payload lock/ELFs and README versions without committing, `just
check` runs `bash tools/check.sh`, and `just release` dispatches the manual
publish workflow. `just update` never commits, pushes or publishes.

## Updating ElNino (new firmware support)

When [BreadJS/elnino](https://github.com/BreadJS/elnino) ships support for a new
PS5 firmware (for example 14.30):

1. **Bump the submodule** and commit the updated `elnino` gitlink:

   ```bash
   git -C elnino fetch origin
   git -C elnino checkout <upstream-commit-or-tag>
   # or take upstream's default branch:
   # git submodule update --remote elnino

   git add elnino
   git commit -m "Bump ElNino to <short-sha>"
   ```

   Staging regenerates `elnino.lock.json` and `payloads.py` writes the same
   commit as `elnino_commit` in `payloads.lock.json`; run
   `firmware/esp32s3/tools/update_doc_versions.py` to update the README version block. The
   release tag then ends with `-elnino-<short-sha>`.

2. **Update the supported firmware docs.** Compare `elnino/README.md` and
   `elnino/src/firmware/supported.js` with `README.md`,
   `firmware/esp32s3/FLASHING.md`, `firmware/esp32s3/README.md` and this guide.
   Add a version only after upstream marks it supported; do not advertise
   work-in-progress versions. The root page already sends every 14.x console to
   `/elnino/`, and ElNino's `SUPPORTED_FIRMWARES` gates its own page, so
   normally no router or host code change is needed.

3. **Validate locally:**

   ```bash
   bash tools/check.sh
   cd firmware/esp32s3
   python3 tools/prepare.py   # run python3 tools/payloads.py first if payloads are missing
   ```

   `prepare.py` prints the staged file count, byte size and percentage of the
   budget. If upstream added or removed staged runtime files, review its ElNino
   selection and exclusions (`elnino_sources`, logo strip, `main.js` overlay
   anchors including the pldmgr autoload anchor, and `ELNINO_EXCLUDED_JS`) and
   the regenerated `elnino.lock.json`. Package verification checks hash
   agreement plus required/excluded ElNino paths (including the payload-sender
   overlay); update those lists if the runtime layout changes intentionally.

4. **Push a PR, publish, and flash.** PR CI builds and verifies the image
   without publishing. After merge to `main`, the push automatically builds and
   publishes a release when the computed tag does not exist yet; the release
   includes both the full image and the no-ShadowMountPlus variant. You can also
   dispatch **Actions → Build ESP32-S3 firmware → Run workflow** manually. Flash
   the release as described in
   [FLASHING.md](../firmware/esp32s3/FLASHING.md).

## Forking and custom builds

Fork the repository and keep the `elnino` submodule initialized. Custom builds
can change the AP SSID/password/channel under **PS5 offline host** in
`idf.py menuconfig`, pin older payload tags with
`python3 tools/payloads.py --kstuff <tag> --shadowmountplus <tag>`, and build
either variant locally with `just build [full|noshadowmount]`. Generated site
files, certificates, SDK config, build output and packages are ignored by Git;
do not commit them. A fresh source build generates its own local self-signed
TLS identity (the packaged release embeds its own, which is not a secret shared
with an Internet service). For a fork's own automation, update workflow
repository references and permissions accordingly.

## Troubleshooting source builds and device checks

From a computer joined to `PS5-Host`, open `http://192.168.4.1/status` or run:

```powershell
nslookup manuals.playstation.net 192.168.4.1
curl.exe -k https://192.168.4.1/
```

- DNS should return `192.168.4.1`.
- If the hotspot is absent, press RESET without holding BOOT and check USB
  power.
- Serial logs use the native USB Serial/JTAG connection at 115200 baud.
- `prepare.py` budget/staging failures report the offending file or size;
  missing payloads usually mean `tools/payloads.py` has not been run.
- `idf.py` missing means ESP-IDF v5.4.2 is not sourced (`IDF_PATH/export.sh`).
- Package verification failures usually mean `prepare.py` was not rerun after a
  payload/lock or ElNino change.

See [PAYLOAD-DELIVERY.md](PAYLOAD-DELIVERY.md) for relay diagnostics and
network behavior.
