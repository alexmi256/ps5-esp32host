# PS5 ESP32 Host — Relapse and ElNino

**Supported firmware:**

- **Relapse:** 7.00 through 13.60
- **ElNino:** 14.00, 14.10, 14.20, 14.22 and 14.23

A standalone Wi-Fi host for the **Relapse** and **ElNino** PS5 exploit chains,
built for the **ESP32-S3-WROOM-1 N16R8 (16 MB flash, 8 MB octal PSRAM)**. The
ESP32 serves both exploit sites and their payload files; the exploit itself runs
on the PS5.

The homepage inspects the PS5 browser's user agent and automatically redirects
any **14.x** console to `/elnino/`. Relapse serves **7.00 through 13.60**;
ElNino supports **14.00, 14.10, 14.20, 14.22 and 14.23**. Other 14.x versions
land on ElNino's unsupported page.

ElNino comes from [BreadJS/elnino](https://github.com/BreadJS/elnino) by
BreadJS, Ascend and GK1899, and is pinned in this repository as a git
submodule (`elnino/`, declared in `.gitmodules`). The exact upstream commit is
recorded in the build's `elnino.lock.json` and `payloads.lock.json` and in the
release tag, which ends with `-elnino-<short-sha>`.

**ElNino payload delivery is automatic (new/experimental):** after the ElNino
chain succeeds, the repo-owned overlay sender waits 15 seconds for `elfldr` and
the console to settle, then makes same-origin requests to the board
(`/send-payloads?file=kstuff.elf`, pauses 10 seconds, then
`/send-payloads?file=shadowmountplus.elf`). `hello_world.elf` stays bundled for
manual diagnostics but is not sent automatically. For each request the board
issues elfldr's HTTP loader request
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console's DHCP IP
on port 9021. The page no longer performs post-boot console network calls:
those native syscall/arena calls were removed after they triggered
CE-108262-9. The bundled `kstuff.elf` is ElKerninoStuff
(`Fenix46/kstuff-ng-14.23`) `v0.1.1`; its primary target is 14.23 no-TF and its
FPKG profile table covers 14.00, 14.10 and 14.23 only (no 14.20 profile), so
14.20 behavior remains experimental; loading an earlier build on 14.20
triggered CE-108262-9 / low-memory errors, and ShadowMountPlus may wait if
kstuff does not start. ShadowMountPlus 1.7beta14a declares support for
14.00–14.42. The sender is new and still needs validation on a real 14.x
console. The committed `hello_world.elf` test payload is built from
`ps5-payload-sdk` `samples/hello_world` (GPL-3.0) and sends a `Hello, world!`
system notification. ElNino runs its own chain; the Relapse R2 payload flow
below does not apply to 14.x consoles.

## Download and flash

Ready-to-flash images are published on the
[Releases page](https://github.com/alexmi256/ps5-esp32host/releases). Every
release names the PS5 payload versions it bundles and ships:

| Asset | Use |
| --- | --- |
| `ps5-host-n16r8.zip` | Extract on Windows and run `py flash.py --port COM5` (recommended) |
| `ps5-host-n16r8.bin` | Complete 16 MB image for `esptool`/ESP-IDF at offset `0x0` |
| `SHA256SUMS` | `sha256sum -c SHA256SUMS` for the image |
| `payloads.lock.json` | Exact upstream releases and ElNino commit baked into that build |
| `elnino.lock.json` | ElNino commit and hashes of its staged runtime files |

1. Download `ps5-host-n16r8.zip` from the newest release and extract it on your
   Windows computer.
2. Install Python 3 if needed. Connect the board with a USB **data** cable,
   preferably through its UART connector.
3. Find the COM port in **Device Manager → Ports (COM & LPT)**.
4. Open PowerShell inside the extracted folder and run:

   ```powershell
   py -m pip install "esptool>=4.8,<5"
   py flash.py --port COM5
   ```

   Replace `COM5` with your port. The script checks the image checksum and
   detected 16 MB flash before replacing the board's firmware and web files.
5. After flashing, press **RESET** and keep the board powered by USB.

If connection fails, hold **BOOT**, tap **RESET**, release **BOOT**, then retry.
For transfer errors, run `py flash.py --port COM5 --baud 115200`.
Do not use this firmware on other ESP32 variants or different flash/PSRAM layouts.

## Successful flash

![Successful ESP32-S3 firmware write and verification](firmware/esp32s3/docs/flash-success.png)

The supplied screenshot shows an ESP32-S3 with 8 MB PSRAM and 16 MB flash.
It wrote the complete 16,777,216-byte image at `0x00000000`, then reported
**Hash of data verified** and **Flash complete**. Your port and transfer time
may differ. This confirms a physical-board flash, not end-to-end PS5 testing.

## Connect the PS5

| Setting | Value |
| --- | --- |
| Wi-Fi network | `PS5-Host` |
| Password | `ps5offline` |
| IP address | Automatic |
| DHCP hostname | Do not specify |
| DNS | Automatic |
| MTU | Automatic |
| Proxy | Do not use |
| Host address | `192.168.4.1` |

Open **User's Guide** on the PS5. Proceed past the local certificate prompt if
one is offered. If automatic DNS does not work, use `192.168.4.1` as primary DNS.
The hotspot has no Internet connection, so an Internet/PSN test can fail while
local hosting works.

On Relapse firmware (7.00–13.60), after the exploit starts the ELF loader,
press **R2** to send:

1. `kstuff.elf`
2. `shadowmountplus.elf`

On ElNino firmware (14.00, 14.10, 14.20, 14.22 or 14.23), the console is
redirected to `/elnino/` and the ElNino chain runs automatically. After
"Jailbreak complete", the staged overlay sender waits 15 seconds for `elfldr`
and the console to settle, then fetches `/send-payloads?file=kstuff.elf` from
the board, pauses 10 seconds, and fetches
`/send-payloads?file=shadowmountplus.elf`. For each request the board sends
elfldr `GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP
on port 9021, which downloads the payload from `192.168.4.1` and spawns it.
The overlay performs no post-boot native syscall or arena calls; that path was
removed after it caused CE-108262-9. `/send-payloads?file=<name>` can also be
called manually for diagnostics: the query parser accepts percent-encoded values
and ignores extra parameters, enforces the exact bundled filename allowlist, and
relays to the requesting IPv4 peer or, if that cannot be determined, the last
DHCP-assigned station IP. `hello_world.elf` remains bundled for manual
diagnostics and is not auto-sent. Payload ELFs under `/payloads/` are served
with an explicit `Content-Length` from a PSRAM buffer because elfldr's HTTP URI
client requires `Content-Length` (chunked responses fail silently in elfldr);
this is the fix after the no-op relay test where the board queued the payload
but nothing ran on the console. Site assets remain chunked. Error responses
(HTTP 400/500) include the reason in the body, and the overlay logs the
response body on failure. This automatic sender is new and experimental, and
needs a real-console run. The firmware ranges describe exploit support;
individual payload compatibility and exploit stability can vary. Hosting the
page does not guarantee a successful exploit run. Reload or reboot the console
if the exploit stalls or crashes.

## What runs on the board

- WPA2 Wi-Fi access point with built-in DHCP for automatic IP configuration.
- Local DNS resolving `manuals.playstation.net` and `ps5.host` to the board.
- HTTP on port 80 and HTTPS on port 443, with User's Guide paths redirected to
  the local homepage.
- Read-only web files and ELF payloads stored in flash.

No Raspberry Pi, Docker, or computer web server is required after flashing.
There is no payload upload UI or over-the-air updater; the payload set is baked
into the image, so a new payload version means a new release and a reflash.

## Bundled PS5 payloads

The upstream console-side payloads are not vendored by hand:
`firmware/esp32s3/tools/payloads.py` downloads them from their upstream
releases and pins tag, size and SHA-256 in
[`payloads/payloads.lock.json`](payloads/payloads.lock.json).

| Bundled file | Source |
| --- | --- |
| `hello_world.elf` | Committed test payload built from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0); sends a `Hello, world!` system notification |
| `kstuff.elf` | [ElKerninoStuff / Fenix46/kstuff-ng-14.23 `v0.1.1`](https://github.com/Fenix46/kstuff-ng-14.23/releases/tag/v0.1.1) |
| `shadowmountplus.elf` | [drakmor/ShadowMountPlus](https://github.com/drakmor/ShadowMountPlus/releases) |

nanoDNS is not bundled or served by this build. Upstream `drakmor/nanoDNS` is a
passive on-console DNS proxy that binds UDP/53 on the console (default
`127.0.0.1`/`::1`), overrides Sony domains to `0.0.0.0`, and forwards other
names to upstream Internet resolvers. This offline ESP32 AP already answers DNS
at `192.168.4.1`: `manuals.playstation.net` and `ps5.host` resolve to the board
and everything else is NXDOMAIN with no upstream. Pointing the PS5 at
`127.0.0.1` would also break the board's User's Guide redirect, so nanoDNS is
dropped from all future builds and is not sent by ElNino or Relapse R2. Its
release notes list PS5 1.00–14.23, but it is still not needed by this offline
host.

`payloads/hello_world.elf` (112,784 bytes, SHA-256
`6a24d47d52cd80c51412e7cbcbb6cbce2754ec609e79558a853f72cc59c520be`) is
committed directly rather than pinned in `payloads.lock.json`; it remains
bundled for manual diagnostic payload-loading tests.

The bundled `kstuff.elf` is ElKerninoStuff `v0.1.1` from
[`Fenix46/kstuff-ng-14.23`](https://github.com/Fenix46/kstuff-ng-14.23/releases/tag/v0.1.1)
(2,071,064 bytes, SHA-256
`53eafcda618a825c5e55a9c19a18eee2d8f9741a0256631288cf9d3cd579e1cd`),
resolved directly from the upstream release asset with its `.sha256` sidecar.
It primarily targets 14.23 no-TF; its FPKG profile table covers 14.00, 14.10
and 14.23 only, with no 14.20 profile, so 14.20 behavior remains experimental
and ShadowMountPlus may wait if kstuff does not start.

The image also serves the ElNino chain from the pinned
[BreadJS/elnino](https://github.com/BreadJS/elnino) submodule. It provides the
ElNino site and its exact upstream `elfldr.elf` under `/elnino/`. Automatic
14.x payload delivery comes from a repo-owned overlay,
`firmware/esp32s3/elnino-overlay/payload-sender.js`, which `prepare.py` stages
as `elnino/src/payload-sender.js` and wires into the staged `src/main.js` after
success; the `elnino/` submodule itself is left untouched. The sender waits
15 seconds after success for `elfldr` and the console to settle, then fetches
`/send-payloads?file=kstuff.elf` from the board, pauses 10 seconds, and fetches
`/send-payloads?file=shadowmountplus.elf`. The board relays each file by
sending elfldr `GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the
console's DHCP IP on port 9021; `pipe=0` keeps the spawned payload from
inheriting elfldr's client connection. Post-boot native syscall/arena code was
removed from the overlay after CE-108262-9. The `/send-payloads?file=<name>`
endpoint is also available for manual/diagnostic use; it accepts percent-encoded
filenames and extra query parameters, enforces the exact allowlist, falls back
from the requesting peer to the last DHCP-assigned station IP, and returns the
specific error reason in the 400/500 response body. `hello_world.elf` remains
bundled for manual diagnostics and is not auto-sent.

`prepare.py` stages only the ElNino runtime subset: it omits
`project-logo.png`, `README.md`, the debug boot duplicates
`src/native/boot.js` and `src/native/boot.original.js`, and
`src/poc/payload.js`, strips the logo line from `index.html`, and patches only
the staged `src/main.js` to load and call the overlay sender. It records the
submodule commit, hashes of all staged ElNino files, and the explicit
`overlay_files` list in `elnino.lock.json`; the overlay file itself is also
listed with its hash in `build-manifest.json`, and `payloads.py` writes the
same `elnino_commit` into `payloads.lock.json`. Both lock files are packaged with each release. The
release tag now ends in `-elnino-<short-sha>` so the ElNino revision is part of
the release identity.

To publish an image with the newest of each, open **Actions → Build ESP32-S3
firmware → Run workflow** and leave the two tag fields empty. The run resolves
the newest release of each project (including ShadowMountPlus prerelease
betas), downloads the ELF or release archive assets, builds the firmware in the
ESP-IDF 5.4.2 container, verifies the package, and publishes a release whose tag
names the payload set and the ElNino short commit (for example
`esp32-n16r8-kstuff-ng-v0.1.1-shadowmountplus-1.7beta14a-elnino-34bfec1`).
Filling a tag field pins or rolls back that one payload; re-running an already
published payload set is a no-op unless **force** is checked.

Both upstream payloads plus the committed exploit files, `hello_world.elf`,
site and pruned ElNino files (including the staged payload-sender overlay) must
fit the 12.94 MiB read-only SPIFFS partition. Staging refuses to build past
70 % of it, and the combined staged set currently uses 7,987,061 bytes (about
7.62 MiB: 5.47 MiB of upstream payloads, plus 2.14 MiB of committed site,
exploit, hello_world and ElNino files; 84.1 % of that 70 % budget), leaving
roughly 1.44 MiB under the budget before a layout change is needed.

## Updating ElNino (new firmware support)

When [BreadJS/elnino](https://github.com/BreadJS/elnino) ships support for a new PS5 firmware (for example 14.30), update the submodule pin, the supported-version docs, and then publish a new image:

1. **Bump the submodule.** Fetch upstream and check out the new commit, or track upstream's default branch, then commit the updated `elnino` gitlink in this repository:

   ```bash
   git -C elnino fetch origin
   git -C elnino checkout <upstream-commit-or-tag>
   # or, to take upstream's default branch:
   # git submodule update --remote elnino

   git add elnino
   git commit -m "Bump ElNino to <short-sha>"
   ```

   Staging regenerates `elnino.lock.json` with the new commit and staged file hashes, and `payloads.py` writes the same commit as `elnino_commit` in `payloads/payloads.lock.json`. The published release tag therefore ends with the new `-elnino-<short-sha>`.

2. **Update the supported firmware docs.** Compare `elnino/README.md` and `elnino/src/firmware/supported.js` with the current statements in `README.md`, `firmware/esp32s3/README.md` and `firmware/esp32s3/FLASHING.md`. Once upstream marks a version supported (for example 14.30), add it to those three files; do **not** advertise versions upstream still marks work-in-progress. The root page already sends every 14.x console to `/elnino/`, and ElNino's `SUPPORTED_FIRMWARES` list gates its own page, so no router or host code change is normally needed.

3. **Validate locally.** Run the check gate and stage the site to confirm the pruned ElNino files still fit the 70 % SPIFFS budget:

   ```bash
   bash tools/check.sh
   cd firmware/esp32s3
   python3 tools/prepare.py   # run python3 tools/payloads.py first if payloads are missing
   ```

   `prepare.py` prints the staged file count, byte size and percentage of the budget. If upstream added or removed staged runtime files, review its ElNino selection and exclusions (`elnino_sources`, the logo line strip, the `main.js` overlay anchors, and `ELNINO_EXCLUDED_JS`) and the regenerated `elnino.lock.json`. Package verification checks hash agreement plus required and excluded ElNino paths (including the payload-sender overlay), so update those lists if the runtime layout changes intentionally.

4. **Push a PR, publish, and flash.** Push the submodule bump and doc updates on a PR; CI builds and verifies the image and uploads a workflow artifact without publishing. After merge, run **Actions → Build ESP32-S3 firmware → Run workflow**, leaving the payload tag fields empty to resolve the newest payload releases (including ShadowMountPlus prerelease betas, or fill one in to pin/roll back a payload). The resulting release tag includes the new ElNino short SHA. Download the release ZIP or `.bin` and flash it as described in [FLASHING.md](firmware/esp32s3/FLASHING.md).

ElNino 14.x payload delivery is automatic and experimental: the staged overlay
sender waits 15 seconds after success for `elfldr` and the console to settle,
fetches `/send-payloads?file=kstuff.elf` from the board, pauses 10 seconds,
then fetches `/send-payloads?file=shadowmountplus.elf`. The board sends elfldr
`GET /?uri=http://192.168.4.1/payloads/<file>?pipe=0` to the console IP on port
9021. Post-boot native syscall/arena calls were removed after CE-108262-9;
`/send-payloads` is also usable manually for diagnostics. `hello_world.elf`
remains bundled for manual diagnostics and is not auto-sent. ShadowMountPlus
1.7beta14a declares support for 14.00–14.42, and the committed `hello_world.elf`
test payload comes from `ps5-payload-sdk` `samples/hello_world` (GPL-3.0).
Validate the sender on a real 14.x console.

## Troubleshooting and source build

From a computer joined to `PS5-Host`, open `http://192.168.4.1/status` or run:

```powershell
nslookup manuals.playstation.net 192.168.4.1
curl.exe -k https://192.168.4.1/
```

DNS should return `192.168.4.1`. If the hotspot is absent, press RESET without
holding BOOT and check USB power. Serial logs use the native USB Serial/JTAG
connection at 115200 baud.

See the [full flashing guide](firmware/esp32s3/FLASHING.md) and
[ESP-IDF source-build instructions](firmware/esp32s3/README.md).
Clone the whole repository with its submodule to build; the firmware uses the
root `src`, `offsets`, `payloads` and `elnino` folders:

```bash
git clone --recursive https://github.com/alexmi256/ps5-esp32host.git
# or, in an existing clone:
git submodule update --init --recursive
```

Run `bash tools/check.sh` from the repository root before building. The check
runs the DNS parser test, Python syntax checks and Python unit tests. Run
`python firmware/esp32s3/tools/payloads.py` once to download the bundled
payloads before the first local build. See the [ESP-IDF source-build instructions](firmware/esp32s3/README.md)
for staging, pruning and packaging details.

This repository packages the Relapse exploit for ESP32 hosting. Original project:
[ntfargo/Relapse-Exploit](https://github.com/ntfargo/Relapse-Exploit).
It also bundles ElNino from [BreadJS/elnino](https://github.com/BreadJS/elnino),
by BreadJS, Ascend and GK1899.
See [LICENSE](LICENSE).
