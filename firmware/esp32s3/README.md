# ESP32-S3 offline PS5 host

An ESP-IDF **v5.4.2** project for the **ESP32-S3-WROOM-1 N16R8**.

- WPA2 2.4 GHz access point (PS5-Host / ps5offline), up to four clients.
- Built-in DHCP gives clients an IP, gateway, subnet mask, lease and local DNS.
- DNS maps manuals.playstation.net and ps5.host to 192.168.4.1.
- HTTP and HTTPS serve the same read-only SPIFFS site; guide paths redirect to /.
- Large ELF files are streamed in 8 KiB chunks, not loaded into board RAM whole.
- Dual-chain image: Relapse (7.00–13.60) and ElNino (14.22/14.23). The root
  page redirects 14.x consoles automatically to `/elnino/`.
- On Relapse, the PS5-side R2 flow runs nanoDNS, Shadow Mount Plus, then kstuff.
- No upload manager, upstream connection, NAT, OTA, or Linux services.

The ElNino chain comes from [BreadJS/elnino](https://github.com/BreadJS/elnino),
pinned as a git submodule in `elnino/`. Only ElNino 14.22 and 14.23 are
supported here; upstream's work-in-progress 14.00, 14.10 and 14.20 entries are
not advertised as supported, and other 14.x versions land on ElNino's
unsupported page. 14.2x payload delivery is not included in this integration:
there is no payload sender yet, and upstream payload ranges may not cover 14.2x.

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
- `nanodns.elf`
- `shadowmountplus.elf`
- `kstuff.elf`
- the pruned ElNino runtime from the `elnino/` submodule under `elnino/`
  (`index.html`, `styles.css`, the exact upstream `elfldr.elf`, and runtime
  `src/**/*.js`)

`prepare.py` stages only the runtime ElNino subset: it strips the project logo
line from `elnino/index.html`, omits `project-logo.png` and `README.md`, and
excludes the debug boot duplicates (`src/native/boot.js`,
`src/native/boot.original.js`) and PoC payload (`src/poc/payload.js`). It also
records the submodule commit and every staged ElNino file hash in
`elnino.lock.json`; `payloads.py` records the same commit as `elnino_commit` in
`payloads/payloads.lock.json`. Both lock files are packaged with each release,
and the release tag includes the ElNino short commit.

The last three payloads come from upstream releases and are not committed:
`payloads.py` resolves nanodns.elf from
[drakmor/nanoDNS](https://github.com/drakmor/nanoDNS),
kstuff.elf from [EchoStretch/kstuff-ng](https://github.com/EchoStretch/kstuff-ng),
and shadowmountplus.elf from [drakmor/ShadowMountPlus](https://github.com/drakmor/ShadowMountPlus).
It writes `payloads/payloads.lock.json` with tag, asset name, size and SHA-256,
and `prepare.py` refuses to stage a payload that disagrees with the lock. Pass
`--nanodns <tag>`, `--kstuff <tag>` or `--shadowmountplus <tag>` to pin a
specific release instead of the newest stable one; set `GITHUB_TOKEN` to avoid
API rate limits. The payload lock is copied into the release package, so an
image can always be traced to the exact upstream versions it serves.

The ElNino chain is hosted from `/elnino/` alongside its `elfldr.elf`, but
14.2x payload delivery is not included in this integration yet: there is no
payload sender for nanoDNS, kstuff or ShadowMountPlus over loopback `:9021`,
and upstream payload ranges may not cover 14.2x.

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
`esp32-n16r8-nanodns-0.4-kstuff-ng-v1.05-shadowmountplus-1.7beta12-elnino-510328a`),
so the same set is never published twice unless **force** is checked. Pushes to
`main` that touch the firmware build a workflow artifact but do not publish.

The static site, pruned ElNino files and payloads share the `web` SPIFFS
partition (12.94 MiB). `tools/prepare.py` and `tools/payloads.py` both refuse
to exceed 70 % of it; the current combined staged set uses roughly 7.5 MiB
(5.5 MiB of payloads). Moving past that limit means shrinking a payload,
dropping one, or changing `partitions.csv` and the app partition size together.

The merged image and ZIP are written under `dist/`. Or flash directly from the
ESP-IDF terminal with `idf.py -p COM5 flash monitor`. The SPIFFS image is included
automatically. For an out-of-tree build, pass its directory to tools/package.py.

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
standalone DNS parser test, syntax-checks the Python tools, and runs the Python
unit tests:

```bash
bash tools/check.sh
```

The individual DNS test can also be run directly without a board:

```bash
cc -std=c11 -Wall -Wextra -Werror main/dns.c tests/test_dns.c -I main -o /tmp/test-ps5-dns
/tmp/test-ps5-dns
```

After flashing, verify DHCP, DNS, HTTPS, complete ELF downloads and R2 on physical
hardware. A successful compiler build alone cannot verify Wi-Fi range, power,
TLS acceptance by a particular PS5 firmware or exploit success.
