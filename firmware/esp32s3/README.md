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
  14.22, 14.23). The root page redirects 14.x consoles automatically to
  `/elnino/`.
- On Relapse, the PS5-side R2 flow runs nanoDNS, Shadow Mount Plus, then kstuff.
- On ElNino, after jailbreak success the staged overlay sender waits 15
  seconds for `elfldr` and the console to settle, then requests same-origin
  `/send-payloads?file=kstuff.elf`, pauses 10 seconds, requests
  `/send-payloads?file=shadowmountplus.elf`, pauses 10 seconds, and requests
  `/send-payloads?file=nanodns.elf`; the board relays each file to elfldr via
  its HTTP `?uri=` loader. `hello_world.elf` remains bundled only for
  diagnostics and is not auto-sent. kstuff is experimental on 14.20 (no FPKG
  profile), so ShadowMountPlus may wait if kstuff does not start; nanoDNS is a
  passive loopback DNS proxy and is effectively inert on this offline host
  (diagnostic 14.20 build, new/experimental).
- No upload manager, upstream connection, NAT, OTA, or Linux services.

The ElNino chain comes from [BreadJS/elnino](https://github.com/BreadJS/elnino)
(by BreadJS, Ascend and GK1899), pinned as a git submodule in `elnino/`.
ElNino supports 14.00, 14.10, 14.20, 14.22 and 14.23 here; other 14.x versions
land on ElNino's unsupported page. On ElNino, 14.x payload delivery is now
automatic (new/experimental diagnostic 14.20 build): after the chain succeeds,
a repo-owned overlay sender waits 15 seconds for `elfldr` and the console to
settle, then requests `/send-payloads?file=kstuff.elf` from the board, pauses
10 seconds, requests `/send-payloads?file=shadowmountplus.elf`, pauses 10
seconds, and requests `/send-payloads?file=nanodns.elf`. The board issues
elfldr's `GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console's
DHCP IP on port 9021 so the page makes no post-boot native syscall/arena calls
(that path was removed after CE-108262-9). `/send-payloads?file=<name>` is also
available for manual/diagnostic calls; it accepts percent-encoded filenames and
extra query parameters, enforces the exact bundled payload allowlist, and
relays to the requesting IPv4 peer or the last DHCP-assigned station IP.
400/500 responses include the failure reason in the body, which the overlay
logs on non-OK responses. Payload ELFs under `/payloads/` are served with an
explicit `Content-Length` from a PSRAM buffer (single `httpd_resp_send`)
because elfldr's URI HTTP loader requires `Content-Length`; chunked responses
are rejected silently by elfldr, which is why the relay previously queued but
no payload ran. Browser site assets remain streamed chunked. `kstuff.elf` is
included in the automatic sequence but remains experimental on 14.20 because
the pinned Fenix46/kstuff-ng-14.23 fork's FPKG profile table covers 14.00,
14.10 and 14.23 only (no 14.20 profile), and loading it previously triggered
CE-108262-9 / low-memory errors; ShadowMountPlus may wait if kstuff does not
start. ShadowMountPlus 1.7beta14 declares support for 14.00–14.42.
`nanodns.elf` is kept in this test build for observation, but `drakmor/nanoDNS`
is a passive on-console DNS proxy payload that binds a local UDP/53 listener
(`127.0.0.1` and `::1` by default), applies local overrides (`*.playstation.com`,
`*.playstation.net`, `*.psndl.net` and similar domains to `0.0.0.0`), and
forwards other queries to upstream resolvers `1.1.1.1`, `8.8.8.8` and
`77.88.8.8` with a timeout; it does not hook or redirect the PS5 system
resolver. On this offline ESP32 host, DHCP advertises `192.168.4.1`, and the
board's DNS responder answers only `manuals.playstation.net` and `ps5.host`
with `192.168.4.1` and returns NXDOMAIN for everything else, with no upstream
Internet. nanoDNS bound to loopback therefore receives no system queries and is
effectively inert; even pointing console DNS at `127.0.0.1` would override
`manuals.playstation.net` to `0.0.0.0` and break the board's User's Guide
redirect, and upstream forwarding cannot work offline. Its only plausible use
is an Internet-connected network with console DNS pointed at it (plus an
exception for `manuals.playstation.net` for local page loading), so consider
dropping it from the ESP32 auto-send (and possibly bundle) later. nanoDNS 0.4
release notes state PS5 1.00–14.23 and PS4 1.00–14.02 support (upstream repo
docs still say only through 13.60). The committed `hello_world.elf` test
payload is built from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0), sends
a `Hello, world!` system notification, and is bundled only for diagnostics (not
auto-sent). Validate on a real 14.x console.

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
Only use this image on the ESP32-S3 N16R8 configuration described above.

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

Under **PS5 offline host**, optionally change SSID/password/channel in menuconfig.
The defaults configure 16 MB QIO flash and 8 MB octal PSRAM. `prepare.py` uses
the `cryptography` module supplied by the ESP-IDF Python environment to create
the TLS identity. It copies `index.html`, `src`, `offsets`, and these bundled
files:

- `elfldr-ps5-1360.elf`
- `kexp_2026_05_25.bin`
- `hello_world.elf`
- `nanodns.elf`
- `shadowmountplus.elf`
- `kstuff.elf`
- the pruned ElNino runtime from the `elnino/` submodule under `elnino/`
  (`index.html`, `styles.css`, the exact upstream `elfldr.elf`, and runtime
  `src/**/*.js`), plus the repo-owned payload-sender overlay staged as
  `elnino/src/payload-sender.js`

`prepare.py` stages only the runtime ElNino subset: it strips the project logo
line from `elnino/index.html`, omits `project-logo.png` and `README.md`,
excludes the debug boot duplicates (`src/native/boot.js`,
`src/native/boot.original.js`) and PoC payload (`src/poc/payload.js`), stages
`elnino-overlay/payload-sender.js` as `elnino/src/payload-sender.js`, and
patches only the staged `elnino/src/main.js` to load it after
`src/userland.js` and call `elnino_send_payloads()` after jailbreak success
(failing loudly if upstream anchors disappear). The `elnino/` submodule files
are never edited. It records the submodule commit, every staged ElNino file
hash, and an explicit `overlay_files` list in `elnino.lock.json`;
`payloads.py` records the same commit as `elnino_commit` in
`payloads/payloads.lock.json`. Both lock files are packaged with each release,
and the release tag includes the ElNino short commit.

`hello_world.elf` is a committed test payload (112,784 bytes, SHA-256
`6a24d47d52cd80c51412e7cbcbb6cbce2754ec609e79558a853f72cc59c520be`), built
from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0), which sends a
`Hello, world!` system notification. It is listed in `prepare.py` but not in
`UPSTREAM`, so it needs no `payloads.lock.json` entry; it stays bundled only
for diagnostics and is not auto-sent.

The last three payloads come from upstream releases and are not committed:
`payloads.py` resolves nanodns.elf from
[drakmor/nanoDNS](https://github.com/drakmor/nanoDNS),
kstuff.elf is the custom [Fenix46/kstuff-ng-14.23](https://github.com/Fenix46/kstuff-ng-14.23)
no-TF 14.xx experimental build (`feat/14.23-no-tf`, commit `0c9b1496`), pinned
via the [alexmi256/kstuff-ng-14.23](https://github.com/alexmi256/kstuff-ng-14.23)
fork release `14.23-no-tf-0c9b149` rather than an EchoStretch release;
[EchoStretch/kstuff-ng](https://github.com/EchoStretch/kstuff-ng) remains the
upstream credit. shadowmountplus.elf comes from
[drakmor/ShadowMountPlus](https://github.com/drakmor/ShadowMountPlus)
(extracting it from the release ZIP). It writes `payloads/payloads.lock.json`
with tag, asset name, size and SHA-256 (plus archive member metadata for ZIP
releases), and `prepare.py` refuses to stage a payload that disagrees with the
lock. Pass
`--nanodns <tag>`, `--kstuff <tag>` or `--shadowmountplus <tag>` to pin a
specific release instead of the newest one (ShadowMountPlus prerelease betas are
included); set `GITHUB_TOKEN` to avoid
API rate limits. The payload lock is copied into the release package, so an
image can always be traced to the exact upstream versions it serves.

The ElNino chain is hosted from `/elnino/` alongside its `elfldr.elf`. After
jailbreak success, the staged overlay sender waits 15 seconds for `elfldr` and
the console to settle, then requests `/send-payloads?file=kstuff.elf` from the
board, pauses 10 seconds, requests
`/send-payloads?file=shadowmountplus.elf`, pauses 10 seconds, and requests
`/send-payloads?file=nanodns.elf`. For each request the board issues elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console's DHCP IP
on port 9021, using `pipe=0` so the spawned payload does not inherit elfldr's
client connection. The overlay has no post-boot native syscall or arena code;
that path was removed after CE-108262-9. The `/send-payloads?file=<name>`
endpoint can also be called manually for diagnostics (it accepts
percent-encoded filenames and extra query parameters, relays to the requesting
IPv4 peer or the last DHCP-assigned station IP, and includes the failure reason
in 400/500 response bodies). `kstuff.elf` is included in the automatic sequence
but remains experimental on 14.20 because the pinned Fenix46/kstuff-ng-14.23
fork has no 14.20 FPKG profile (its table covers 14.00, 14.10 and 14.23), and
ShadowMountPlus may wait if kstuff does not start. ShadowMountPlus 1.7beta14
declares support for 14.00–14.42. `nanodns.elf` is kept in this test build for
observation but is a passive loopback DNS proxy and is effectively inert on
this offline host (board DNS at `192.168.4.1` returns NXDOMAIN for other names,
no upstream Internet; see the nanoDNS note above). nanoDNS 0.4 release notes
state PS5 1.00–14.23 / PS4 1.00–14.02 support, not 13.60; consider dropping it
from auto-send later. This sender is a diagnostic build for 14.20, is new and
experimental, and needs a real-console run. The committed `hello_world.elf`
test payload stays bundled only for diagnostics and is not auto-sent; it comes
from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0).

Generated site, certificate keys, SDK config, build products and packages are
Git-ignored.

## Publishing an image

`.github/workflows/build-firmware.yml` does the whole cycle in the
`espressif/idf:v5.4.2` container: unit-test the DNS parser, resolve and download
the payloads, stage, build, package, verify the zip and image, and upload
`dist/` as a workflow artifact.

Trigger it from **Actions → Build ESP32-S3 firmware → Run workflow** when a
payload project publishes a release. The release tag enumerates the payload set
and includes the ElNino short commit as a suffix (for example
`esp32-n16r8-nanodns-0.4-kstuff-ng-14.23-no-tf-0c9b149-shadowmountplus-1.7beta14-elnino-34bfec1`),
so the same set is never published twice unless **force** is checked. Pushes to
`main` that touch the firmware build a workflow artifact but do not publish.

The static site, pruned ElNino files and payloads share the `web` SPIFFS
partition (12.94 MiB). `tools/prepare.py` and `tools/payloads.py` both refuse
to exceed 70 % of it; the current combined staged set uses 8,110,374 bytes
(about 7.73 MiB: 5.59 MiB of upstream payloads plus 2.15 MiB of committed
site, exploit, hello_world and ElNino files; 85.4 % of that 70 % budget).
Moving past that limit means shrinking a payload, dropping one, or changing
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

   Confirm the pruned ElNino staging still stays under 70 % of the `web` SPIFFS partition. If upstream adds or removes runtime files, review `tools/prepare.py`'s ElNino selection (`elnino_sources`), logo strip, `main.js` overlay patch anchors and `ELNINO_EXCLUDED_JS` exclusions, and inspect `elnino.lock.json`. Package verification (`tools/verify_package.py`) checks that the manifest, lock and staged files agree by hash and enforces the required/excluded ElNino path lists (including the payload-sender overlay).

4. **Publish and flash.** Push a PR first: CI builds, packages and verifies the image and uploads a workflow artifact, but does not publish. After merge, run **Actions → Build ESP32-S3 firmware → Run workflow** with the three payload tag inputs empty to take each project's newest release, including ShadowMountPlus prerelease betas (fill one in only to pin or roll back a payload). The new release tag ends with the new `-elnino-<short-sha>`. Download the release ZIP and flash it as described in [FLASHING.md](FLASHING.md), or flash the `.bin` at `0x0`.

ElNino 14.x payload delivery is automatic and experimental (diagnostic 14.20
build): the staged overlay sender waits 15 seconds after success for `elfldr`
and the console to settle, requests `/send-payloads?file=kstuff.elf` from the
board, pauses 10 seconds, requests
`/send-payloads?file=shadowmountplus.elf`, pauses 10 seconds, and requests
`/send-payloads?file=nanodns.elf`. The board sends elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP on port
9021. Post-boot native syscall/arena calls were removed after CE-108262-9, and
`/send-payloads` is available for manual/diagnostic use; it accepts
percent-encoded filenames and extra query parameters, enforces the exact bundled
payload allowlist, falls back from the requesting peer to the last DHCP-assigned
station IP, and returns the failure reason in 400/500 response bodies.
`hello_world.elf` remains bundled only for diagnostics and is not auto-sent.
`kstuff.elf` is included but remains experimental on 14.20 because the pinned
Fenix46/kstuff-ng-14.23 fork has no 14.20 FPKG profile (its table covers 14.00,
14.10 and 14.23), so ShadowMountPlus may wait if kstuff does not start.
ShadowMountPlus 1.7beta14 declares support for 14.00–14.42. `nanodns.elf` is
kept in this test build for observation, but nanoDNS 0.4 is a passive loopback
DNS proxy that is effectively inert on this offline ESP32 host (board DNS at
`192.168.4.1` NXDOMAINs other names, no upstream Internet; default overrides
would also map `manuals.playstation.net` to `0.0.0.0`); its 0.4 release notes
state PS5 1.00–14.23 / PS4 1.00–14.02 support, not 13.60. Consider dropping
nanoDNS from auto-send later. The committed `hello_world.elf` test payload is
built from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0). Validate the
sender on a real 14.x console.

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
