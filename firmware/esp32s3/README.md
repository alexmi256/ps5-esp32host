# ESP32-S3 offline PS5 host

An ESP-IDF **v5.4.2** project for the **ESP32-S3-WROOM-1 N16R8**.

- WPA2 2.4 GHz access point (PS5-Host / ps5offline), up to four clients.
- Built-in DHCP gives clients an IP, gateway, subnet mask, lease and local DNS.
- DNS maps manuals.playstation.net and ps5.host to 192.168.4.1.
- HTTP and HTTPS serve the same read-only SPIFFS site; guide paths redirect to /.
- Payload ELFs under `/payloads/` are served with an explicit `Content-Length`
  from a PSRAM buffer because elfldr's HTTP URI client requires
  `Content-Length` (chunked responses fail silently in elfldr). Site assets
  remain streamed in 8 KiB chunks.
- Dual-chain image: Relapse (7.00–13.60) and ElNino (14.00, 14.10, 14.20,
  14.22, 14.23, 14.40, 14.42). The root page redirects 14.x consoles
  automatically to `/elnino/`.
- On Relapse, the PS5-side R2 flow runs kstuff, then Shadow Mount Plus.
- On ElNino, the staged overlay sender runs the restored auto-send sequence:
  after jailbreak success it waits 15 seconds for `elfldr` and the console to
  settle, fetches same-origin `/send-payloads?file=kstuff.elf`, polls
  `/relay-status` until that relay is `done` or `error`, pauses 10 seconds, then
  fetches `/send-payloads?file=shadowmountplus.elf` and polls its status too;
  the board relays each file to elfldr via its HTTP `?uri=` loader.
  `hello_world.elf` stays bundled for manual diagnostics only, and the staged
  build suppresses upstream ElNino's online Payload Manager auto-load.
  (new/experimental)
- No upload manager, upstream connection, NAT, OTA, or Linux services.

The ElNino chain comes from [BreadJS/elnino](https://github.com/BreadJS/elnino)
(by BreadJS, Ascend and GK1899), pinned as a git submodule in `elnino/` at
upstream main `8f31ebd` (bumped from `eb72762`). This upstream update adds PS5
14.40/14.42 support (new `src/firmware/offsets/14.40.js`, `14.42.js`,
`src/firmware/calibration/14.40.js` and `14.42.js`, plus updated `supported.js`,
`boot.fast.js`, `arw.js` and `fontranges-entry.js`; the upstream `elfldr.elf`
was rebuilt at the same size), and all four new firmware files are staged.
ElNino supports 14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and 14.42 here; other
14.x versions land on ElNino's unsupported page. On ElNino, 14.x payload
delivery is now automatic (new/experimental):
after the chain succeeds, the repo-owned overlay waits 15 seconds for `elfldr`
and the console to settle, fetches `/send-payloads?file=kstuff.elf`
(ElKerninoStuff 0.1.4) from the board, polls `/relay-status` until that relay
reports `done` or `error` (elfldr download/spawn complete), pauses 10 seconds,
and then fetches `/send-payloads?file=shadowmountplus.elf`, polling its relay
status too. `hello_world.elf` stays bundled for manual diagnostics only. The
staged build suppresses upstream ElNino's online Payload Manager auto-load (a
top-level navigation to `raw.githubusercontent.com`, unreachable on this offline
AP and disruptive to the board relay), so the pldmgr ELF is not bundled. The
upstream `tools/host.js`, `README.md`, `LICENSE` and payloads are also not
staged. The board issues elfldr's `GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to
the console's DHCP IP on port 9021 so the page makes no post-boot native
syscall/arena calls (that path was removed after CE-108262-9).
`/send-payloads?file=<name>` is also available for manual/diagnostic calls; it
accepts percent-encoded filenames and extra query parameters, enforces the
exact bundled payload allowlist, returns HTTP 409 while another relay is
running, and relays to the requesting IPv4 peer or the last DHCP-assigned
station IP. 400/500 responses include the failure reason in the body, which the
overlay logs on non-OK responses. `/relay-status` returns JSON diagnostics for
the current job (`file`, `state`, `connected`, elfldr HTTP `status`, drained
`bytes`, `detail`) and returns 200 with state `idle` before any job. Payload ELFs
under `/payloads/` are served with an explicit `Content-Length` from a PSRAM
buffer (single `httpd_resp_send`) because elfldr's URI HTTP loader requires
`Content-Length`; chunked responses are rejected silently by elfldr, which is
why the relay previously queued but no payload ran. Browser site assets remain
streamed chunked. nanoDNS is not bundled, served, or sent by ElNino or Relapse.
The bundled `kstuff.elf` is a custom build of ElKerninoStuff `v0.1.4` from the
`alexmi256/kstuff-ng-14.23` fork (`v0.1.4-151f3d3`), built from upstream
`Fenix46/kstuff-ng-14.xx` (renamed from `kstuff-ng-14.23`) main `151f3d3` four
commits after `v0.1.4`; upstream has not tagged `v0.1.5` yet and the version
notification stays `0.1.4`.
It supports FPKG profiles for 14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and
14.42, using alias-L2/DMA bootstrap support for 14.00/14.10 instead of the
retired WRITE_MEMORY/MP4 far-write path, and includes 14.40/14.42 kernel offset
tables, FPKG/MSGBUF profiles and ShellCore tables; the legacy pre-14.00
bootstrap and the `FPKG_FW_14_PLUS` switch were removed in v0.1.3. `v0.1.4`
speeds up alias-L2 installation with an event-driven race spin, merged A53
reads/readbacks and removal of a redundant cache-eviction read (~51.4 s →
~20.2 s measured FPKG patch install; `DIAG RACE`, `DIAG ALIASREAD` and
`DIAG INSTALL` diagnostics go to klog and `/data/kstuff_p3.log`). 14.23 remains
the primary hardware-verified target while the 14.20/14.22/14.40/14.42 profiles
are supported. ShadowMountPlus 1.7beta14a declares support for 14.00–14.42. The
committed `hello_world.elf` test payload is built from `ps5-payload-sdk`
`samples/hello_world` (GPL-3.0) and sends a `Hello, world!` system
notification. Validate on a real 14.x console.

### kstuff v0.1.4 alias-L2 FPKG support

ElKerninoStuff `v0.1.4` (upstream `Fenix46/kstuff-ng-14.xx`, formerly
`kstuff-ng-14.23`) supports FPKG profiles for
14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and 14.42. Its PS5 14.00/14.10
alias-L2 FPKG support uses the DMA/alias-L2 bootstrap instead of the retired
WRITE_MEMORY/MP4 far-write path (A53/MSGBUF verified and the 14.10 kernel table
verified), and it includes 14.40/14.42 kernel offset tables, FPKG/MSGBUF
profiles and ShellCore tables (14.42 reuses the 14.40 A53/ShellCore layout).
The legacy pre-14.00 FPKG/A53 bootstrap, WRITE_MEMORY/far-write backends,
old worker blobs and the `FPKG_FW_14_PLUS` switch were removed in v0.1.3. This
image uses the fork's custom `v0.1.4-151f3d3` build of upstream main `151f3d3`
(4 commits after `v0.1.4`; PR #13 properly sizes `shared_area` for
`KSTUFF_KELF_NO_TF` without P2/P3 and PR #21 ignores P3 watchdog timestamps
newer than now, fixing the P3 watchdog underflow), not the upstream `v0.1.4`
release asset directly; upstream has not tagged `v0.1.5` yet and the version
notification remains `0.1.4`.

`v0.1.4` speeds up alias-L2 FPKG installation with an event-driven race spin
that stops 300 ms after the A53 coredump event is readable (8 s fallback; race
~32 s → ~12 s), merged A53 reads/readbacks (L1[1]/touched L2/GET_MMU snapshot
in one round-trip; exec and dispatch descriptors in a single 0x28-byte
readback), and removal of a redundant cache-eviction read (~2.9 s). Timing
diagnostics `DIAG RACE`, `DIAG ALIASREAD` and `DIAG INSTALL` are written to
klog and `/data/kstuff_p3.log`; measured FPKG patch install is ~20.2 s
(down from ~51.4 s) across the 14.00–14.42 profiles listed as tested
(contributor: eymenhuda PR #17). 14.23 remains the primary hardware-verified
target; 14.20, 14.22, 14.40 and 14.42 profiles are supported. Also note
kstuff-lite v1.11 only declares support for 1.00–13.60, and ShadowMountPlus's
kstuff auto-pause sysentvec table stops at 13.20, so auto-pause is unsupported
on 14.x (non-launch-blocking).

See [FLASHING.md](FLASHING.md) for programming a release and connecting the PS5.

## Ready-to-flash firmware

Download `ps5-host-n16r8.zip` from the repository's
[Releases page](https://github.com/alexmi256/ps5-esp32host/releases) and extract
it on your Windows PC. Install Python 3, open PowerShell in the extracted
folder, and run:

```powershell
py -m pip install "esptool>=4.8,<5"
py flash.py --port COM5
```

Replace `COM5` with the board's port from Device Manager. Use a USB data cable.
The package contains the complete firmware and website; no Raspberry Pi,
Docker, or separate Python web server is needed while the board is running.
Only use this image on the ESP32-S3 N16R8 configuration described above. The
standard `full` release includes ShadowMountPlus (`shadowmountplus.elf`) and
auto-sends it after kstuff on ElNino. Every published full release also
automatically includes the **no-ShadowMountPlus** variant built from the same
commit and payload pins as `ps5-host-n16r8-noshadowmount.zip`,
`ps5-host-n16r8-noshadowmount.bin` and `SHA256SUMS-noshadowmount`. That variant
(`variant=noshadowmount`) omits ShadowMountPlus and auto-sends only kstuff; a
variant-only build is still available from the workflow with
`variant=noshadowmount` and `publish=false`, or locally with `--variant
noshadowmount` on `prepare.py`, `package.py` and `verify_package.py`. The
workflow refuses to publish a non-full variant as a new release; the normal
full release includes both variants automatically, so no manual asset upload is
needed.

![Verified firmware write on an ESP32-S3 N16R8](docs/flash-success.png)

The screenshot confirms a successful physical-board flash and data verification.
Wi-Fi, DHCP and PS5 execution should still be checked after boot using the
[connection and troubleshooting instructions](FLASHING.md).

## Build from source

Install the official [ESP-IDF v5.4.2 toolchain](https://docs.espressif.com/projects/esp-idf/en/v5.4.2/esp32s3/get-started/index.html).
Open its configured terminal (or source `export.sh` on Linux). Clone the
**whole repository** with submodules, or initialize the submodule in an existing
clone; this subdirectory is not standalone and `prepare.py` needs `elnino/`.

```bash
git clone --recursive https://github.com/alexmi256/ps5-esp32host.git
cd ps5-esp32host
# In an existing clone, run this instead of the clone above:
# git submodule update --init --recursive

bash tools/check.sh          # run the local DNS/Python check gate from repo root

cd firmware/esp32s3
python tools/payloads.py     # download the bundled PS5 payloads from upstream
python tools/prepare.py
idf.py set-target esp32s3
idf.py menuconfig
idf.py build
python tools/package.py
```

To build the optional no-ShadowMountPlus image instead, add
`--variant noshadowmount` to `prepare.py`, `package.py` and
`verify_package.py` (the default `full` variant keeps ShadowMountPlus). Both
variants keep the standard `ps5-host-n16r8.*` package filenames locally; the
variant omits `payloads/shadowmountplus.elf` from the staged site/manifest and
filters it out of the packaged `payloads.lock.json` (with `payload_bytes`
recomputed for kstuff only, 2,031,528 bytes), and patches the staged overlay's
`ELNINO_AUTO_PAYLOADS` list to `['kstuff.elf']`. Published releases rename the
variant assets to `ps5-host-n16r8-noshadowmount.*` and automatically include
them alongside the full assets.

Under **PS5 offline host**, optionally change SSID/password/channel in menuconfig.
The defaults configure 16 MB QIO flash and 8 MB octal PSRAM. `prepare.py` uses
the `cryptography` module supplied by the ESP-IDF Python environment to create
the TLS identity. It copies `index.html`, `src`, `offsets`, and these bundled
files:

- `elfldr-ps5-1360.elf`
- `kexp_2026_05_25.bin`
- `hello_world.elf` (bundled diagnostic payload; manual diagnostics only)
- `shadowmountplus.elf` (full variant only; auto-sent 10 seconds after kstuff's relay completes)
- `kstuff.elf` (auto-sent first after the 15-second settle delay)
- the pruned ElNino runtime from the `elnino/` submodule under `elnino/`
  (`index.html`, `styles.css`, the exact upstream `elfldr.elf`, and runtime
  `src/**/*.js`), plus the repo-owned payload-sender overlay staged as
  `elnino/src/payload-sender.js`

`prepare.py` stages only the runtime ElNino subset: it strips the project logo
line from `elnino/index.html`, omits `project-logo.png`, `README.md`, `LICENSE`
and `payloads/pldmgr_v0.6.6.elf`, excludes the debug boot duplicates
(`src/native/boot.js`, `src/native/boot.original.js`) and PoC payload
(`src/poc/payload.js`), stages `elnino-overlay/payload-sender.js` as
`elnino/src/payload-sender.js`, and patches only the staged `elnino/src/main.js`
to load it after `src/userland.js`, call `elnino_send_payloads()` after
jailbreak success, and then `return;` before upstream's online Payload Manager
autoload block (failing loudly if any upstream anchor, including the pldmgr
autoload URL line, disappears). The `elnino/` submodule files are never edited.
It records the submodule commit, every staged ElNino file hash (29 files: 28
upstream runtime files plus the overlay), and an explicit `overlay_files` list
in `elnino.lock.json`; `payloads.py` records the same commit as `elnino_commit`
in `payloads/payloads.lock.json`. Both lock files are packaged with each
release, and the release tag includes the ElNino short commit.

`hello_world.elf` is a committed test payload (112,784 bytes, SHA-256
`6a24d47d52cd80c51412e7cbcbb6cbce2754ec609e79558a853f72cc59c520be`), built
from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0), which sends a
`Hello, world!` system notification. It is listed in `prepare.py` but not in
`UPSTREAM`, so it needs no `payloads.lock.json` entry. It stays bundled for
manual diagnostics only and is not auto-sent.

The last two payloads come from published releases and are not committed:
`payloads.py` resolves kstuff.elf from the fork
[`alexmi256/kstuff-ng-14.23`](https://github.com/alexmi256/kstuff-ng-14.23/releases/tag/v0.1.4-151f3d3)
tag `v0.1.4-151f3d3`, a custom build of upstream
[`Fenix46/kstuff-ng-14.xx`](https://github.com/Fenix46/kstuff-ng-14.xx)
main `151f3d3dacea660a3108052bd843d3630b27eae0` (4 commits after `v0.1.4`
tag `475ef35`; PR #13 properly sizes `shared_area` for `KSTUFF_KELF_NO_TF`
without P2/P3 and PR #21 ignores P3 watchdog timestamps newer than now, fixing
the P3 watchdog underflow) because upstream has not tagged `v0.1.5` yet.
The upstream repo was renamed from `Fenix46/kstuff-ng-14.23` to
`Fenix46/kstuff-ng-14.xx`; the fork keeps the legacy name, and the payload
version notification stays `0.1.4`. It primarily targets 14.23 no-TF and
supports FPKG profiles for 14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and
14.42. The release is fetched directly from
`https://github.com/alexmi256/kstuff-ng-14.23/releases/tag/v0.1.4-151f3d3`
with its `.sha256` sidecar (2,031,528 bytes, SHA-256
`e9c6b7a003f4b15165b4c7c16c20e4238f89e7c2864f5e97cbca413a40a91cd6`).
shadowmountplus.elf comes from
[drakmor/ShadowMountPlus](https://github.com/drakmor/ShadowMountPlus)
(extracting it from the release ZIP). It writes `payloads/payloads.lock.json`
with tag, asset name, size and SHA-256 (plus archive member metadata for ZIP
releases), and `prepare.py` refuses to stage a payload that disagrees with the
lock. Pass `--kstuff <tag>` or `--shadowmountplus <tag>` to pin a
specific release instead of the newest one (ShadowMountPlus prerelease betas are
included); set `GITHUB_TOKEN` to avoid
API rate limits. The payload lock is copied into the release package, so an
image can always be traced to the exact upstream versions it serves.

nanoDNS is dropped from all future builds and is not bundled, served, or sent by
ElNino or Relapse R2. Upstream `drakmor/nanoDNS` is a passive on-console DNS
proxy binding UDP/53 on the console (default `127.0.0.1`/`::1`), overriding Sony
domains to `0.0.0.0` and forwarding other names to upstream Internet resolvers.
This offline ESP32 AP already answers DNS at `192.168.4.1`: it resolves
`manuals.playstation.net` and `ps5.host` to the board and returns NXDOMAIN for
everything else with no upstream. Pointing the PS5 at `127.0.0.1` would also
break the board's User's Guide redirect. Its release notes list PS5
1.00–14.23, but it is still not needed by this offline host.

The ElNino chain is hosted from `/elnino/` alongside its `elfldr.elf`. After
jailbreak success, the staged overlay runs the restored auto-send sequence: it
waits 15 seconds for `elfldr` and the console to settle, then fetches
`/send-payloads?file=kstuff.elf` (ElKerninoStuff 0.1.4) from the board and
polls `/relay-status` until the relay reports `done` or `error` (elfldr
download/spawn complete); only then does it pause 10 seconds and fetch
`/send-payloads?file=shadowmountplus.elf`, polling its relay status too.
`hello_world.elf` stays bundled for manual diagnostics only. The staged build
also suppresses upstream ElNino's online Payload Manager auto-load so the page
stays alive on the board relay; pldmgr is not bundled. For each request the
board issues elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console's DHCP IP
on port 9021, using `pipe=0` so the spawned payload does not inherit elfldr's
client connection. The overlay has no post-boot native syscall or arena code;
that path was removed after CE-108262-9. The `/send-payloads?file=<name>`
endpoint can also be called manually for diagnostics (it accepts percent-encoded
filenames and extra query parameters, relays to the requesting IPv4 peer or the
last DHCP-assigned station IP, returns HTTP 409 while another relay is running,
and includes the failure reason in 400/500 response bodies). `/relay-status`
returns JSON diagnostics for the current job (`file`, `state`, `connected`,
elfldr HTTP `status`, drained `bytes`, `detail`) and returns 200 with state
`idle` before any job. This sender is new and experimental and needs a
real-console run. ShadowMountPlus 1.7beta14a declares support for 14.00–14.42,
and the committed `hello_world.elf` test payload comes from `ps5-payload-sdk`
`samples/hello_world` (GPL-3.0).

Generated site, certificate keys, SDK config, build products and packages are
Git-ignored.

## Publishing an image

`.github/workflows/build-firmware.yml` does the whole cycle in the
`espressif/idf:v5.4.2` container: unit-test the DNS parser, resolve and download
the payloads, stage, build, package, verify the zip and image, and upload
`dist/` as a workflow artifact.

Trigger it from **Actions → Build ESP32-S3 firmware → Run workflow** when a
payload project publishes a release. The `variant` input defaults to `full`
(including ShadowMountPlus); a published full run builds both the full image
and the no-ShadowMountPlus variant in the same job and publishes both asset
sets in the same GitHub release automatically. Choose `noshadowmount` with
`publish=false` only for a variant-only artifact build without publishing.
Publishing a non-full variant as a new tag is refused. The release tag
enumerates the payload set
and includes the ElNino short commit as a suffix (for example
`esp32-n16r8-kstuff-ng-v0.1.4-151f3d3-shadowmountplus-1.7beta14a-elnino-8f31ebd`),
so the same set is never published twice unless **force** is checked. Pushes to
`main` that touch the firmware build a workflow artifact but do not publish.

The static site, pruned ElNino files and payloads share the `web` SPIFFS
partition (12.94 MiB). `tools/prepare.py` and `tools/payloads.py` both refuse
to exceed 70 % of it; the current combined full staged set uses 7,954,690 bytes
(about 7.59 MiB: 5.44 MiB of upstream payloads plus 2.15 MiB of committed
site, exploit, hello_world and ElNino files; 83.8 % of that 70 % budget). The
`noshadowmount` variant omits ShadowMountPlus and shortens the staged overlay
line, using 4,286,907 bytes (about 4.09 MiB, 45.1 % of the same budget).
Moving past the full limit means shrinking a payload, dropping one, or changing
`partitions.csv` and the app partition size together.

The merged image and ZIP are written under `dist/`. Or flash directly from the
ESP-IDF terminal with `idf.py -p COM5 flash monitor`. The SPIFFS image is included
automatically. For an out-of-tree build, pass its directory to tools/package.py.

## Updating ElNino (new firmware support)

When [BreadJS/elnino](https://github.com/BreadJS/elnino) adds support for a new PS5 firmware (for example 14.30), bump the submodule, update the docs, and rebuild:

1. **Bump the submodule.** From the repository root, fetch upstream and check out the new commit (or track upstream's default branch), then commit the updated `elnino` gitlink:

   ```bash
   git -C elnino fetch origin
   git -C elnino checkout <upstream-commit-or-tag>
   # or, to take upstream's default branch:
   # git submodule update --remote elnino

   git add elnino
   git commit -m "Bump ElNino to <short-sha>"
   ```

   Staging writes the new commit and hashes of every staged ElNino file into `elnino.lock.json`; `payloads.py` records the same commit as `elnino_commit` in `payloads/payloads.lock.json`. The release tag gets a new `-elnino-<short-sha>` suffix.

2. **Update the supported firmware statements.** Check `elnino/README.md` and `elnino/src/firmware/supported.js`, then update the supported ranges in the root `README.md`, `firmware/esp32s3/README.md` and `firmware/esp32s3/FLASHING.md`. Only advertise versions upstream marks supported; keep work-in-progress versions out of the supported list. The root page already routes all 14.x consoles to `/elnino/` and ElNino's `SUPPORTED_FIRMWARES` list decides what its page accepts, so router and host code normally need no change.

3. **Check the staging and budget locally.** Run the check gate and `prepare.py` (after `tools/payloads.py` has populated the bundled payloads):

   ```bash
   bash tools/check.sh
   cd firmware/esp32s3
   python3 tools/prepare.py
   ```

   Confirm the pruned ElNino staging still stays under 70 % of the `web` SPIFFS partition. If upstream adds or removes runtime files, review `tools/prepare.py`'s ElNino selection (`elnino_sources`), logo strip, `main.js` overlay patch anchors (including the upstream pldmgr autoload URL anchor used to suppress online Payload Manager loading) and `ELNINO_EXCLUDED_JS` exclusions, and inspect `elnino.lock.json`. Package verification (`tools/verify_package.py`) checks that the manifest, lock and staged files agree by hash and enforces the required/excluded ElNino path lists (including the payload-sender overlay).

4. **Publish and flash.** Push a PR first: CI builds, packages and verifies the image and uploads a workflow artifact, but does not publish. After merge, run **Actions → Build ESP32-S3 firmware → Run workflow** with the two payload tag inputs empty to take each project's newest release, including ShadowMountPlus prerelease betas (fill one in only to pin or roll back a payload). The new release tag ends with the new `-elnino-<short-sha>` and the release automatically includes both the full and no-ShadowMountPlus variants. Download the release ZIP and flash it as described in [FLASHING.md](FLASHING.md), or flash the `.bin` at `0x0`.

ElNino 14.x payload delivery is automatic and experimental: the staged overlay
sender waits 15 seconds after success for `elfldr` and the console to settle,
fetches `/send-payloads?file=kstuff.elf` (ElKerninoStuff 0.1.4), polls
`/relay-status` until that relay reports `done` or `error`, pauses 10 seconds,
then fetches `/send-payloads?file=shadowmountplus.elf` and polls its status too.
`hello_world.elf` stays bundled for manual diagnostic use only. The staged build
suppresses upstream ElNino's online Payload Manager auto-load so the page stays
on the board relay; pldmgr is not bundled. The board sends elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP on port
9021. Post-boot native syscall/arena calls were
removed after CE-108262-9, and `/send-payloads` is available for manual/diagnostic
use; it accepts percent-encoded filenames and extra query parameters, enforces
the exact bundled payload allowlist, returns HTTP 409 while another relay is
running, falls back from the requesting peer to the last DHCP-assigned station
IP, and returns the failure reason in 400/500 response bodies. `/relay-status`
returns JSON diagnostics for the current job and is 200 with state `idle` before
any job. ShadowMountPlus 1.7beta14a declares support for 14.00–14.42, and the
committed `hello_world.elf` test payload is built from `ps5-payload-sdk`
`samples/hello_world` (GPL-3.0). Validate the sender on a real 14.x console.

## Flash layout

| Partition | Offset | Size |
| --- | --- | --- |
| NVS | 0x9000 | 24 KiB |
| PHY | 0xf000 | 4 KiB |
| Application | 0x10000 | 3 MiB |
| Read-only site (SPIFFS) | 0x310000 | 12.94 MiB |

SPIFFS uses 128-byte filename fields for nested site paths. Staging rejects
missing payloads, invalid ELF magic and excessive total size. Mount errors stop
boot rather than formatting away the site. HTTP and HTTPS use different control
ports so they can run together. DHCP starts with the AP's network interface;
the serial log reports each assigned IP.

## Host checks

Run the local check gate from the repository root; it compiles and runs the
standalone DNS parser and payload relay helper tests, syntax-checks the Python
tools, and runs the Python unit tests:

```bash
bash tools/check.sh
```

The individual tests can also be run directly without a board:

```bash
cc -std=c11 -Wall -Wextra -Werror main/dns.c tests/test_dns.c -I main -o /tmp/test-ps5-dns
/tmp/test-ps5-dns
cc -std=c11 -Wall -Wextra -Werror main/payload_relay.c tests/test_payload_relay.c -I main -o /tmp/test-ps5-payload-relay
/tmp/test-ps5-payload-relay
```

After flashing, verify DHCP, DNS, HTTPS, complete ELF downloads and R2 on physical
hardware. A successful compiler build alone cannot verify Wi-Fi range, power,
TLS acceptance by a particular PS5 firmware or exploit success.
