# ESP32-S3 offline PS5 host

An ESP-IDF **v5.4.2** project for the **ESP32-S3-WROOM-1 N16R8** (16 MB flash,
8 MB octal PSRAM).

- WPA2 2.4 GHz access point (`PS5-Host` / `ps5offline`), up to four clients,
  with built-in DHCP and local DNS.
- HTTP and HTTPS serve the same read-only SPIFFS site; guide paths redirect to
  `/`. Payload ELFs under `/payloads/` are served with `Content-Length` from a
  PSRAM buffer; browser site assets remain chunked.
- Dual-chain image: Relapse (7.00–13.60) and ElNino (14.00, 14.10, 14.20,
  14.22, 14.23, 14.40, 14.42). The root page redirects 14.x consoles to
  `/elnino/`.
- On Relapse, the PS5-side R2 flow runs kstuff then ShadowMountPlus. On ElNino,
  a repo-owned overlay auto-sends kstuff then ShadowMountPlus after jailbreak
  success (new/experimental); `hello_world.elf` stays bundled for manual
  diagnostics only, and nanoDNS is not bundled.
- No upload manager, upstream connection, NAT or OTA.

See the root [README](../../README.md) for user flashing and connection steps,
[FLASHING.md](FLASHING.md) for the packaged flashing guide,
[docs/PAYLOAD-DELIVERY.md](../../docs/PAYLOAD-DELIVERY.md) for device-side
payload flow and network details, and
[docs/DEVELOPMENT.md](../../docs/DEVELOPMENT.md) for full build, staging,
pin-update, automation and troubleshooting documentation.

## Flash layout

| Partition | Offset | Size |
| --- | --- | --- |
| NVS | 0x9000 | 24 KiB |
| PHY | 0xf000 | 4 KiB |
| Application | 0x10000 | 3 MiB |
| Read-only site (SPIFFS) | 0x310000 | 12.94 MiB |

SPIFFS uses 128-byte filename fields for nested site paths. Staging rejects
missing payloads, invalid ELF magic and excessive total size; mount errors stop
boot rather than formatting away the site. HTTP and HTTPS use different
control ports so they can run together. DHCP starts with the AP's network
interface and the serial log reports each assigned IP.

## Build from source

Install the official
[ESP-IDF v5.4.2 toolchain](https://docs.espressif.com/projects/esp-idf/en/v5.4.2/esp32s3/get-started/index.html).
Open its configured terminal (or source `export.sh` on Linux). Clone the
**whole repository** with submodules, or initialize the submodule in an existing
clone; this directory is not standalone and `prepare.py` needs `elnino/`.

```bash
git clone --recursive https://github.com/alexmi256/ps5-esp32host.git
cd ps5-esp32host
# In an existing clone, run this instead of the clone above:
# git submodule update --init --recursive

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
`verify_package.py` for the optional no-ShadowMountPlus image. The default
`full` variant keeps ShadowMountPlus. If [`just`](https://github.com/casey/just)
is installed, `just build [full|noshadowmount]` wraps the whole sequence
(requiring ESP-IDF v5.4.2 via `PATH` or `IDF_PATH/export.sh`); `just` is
optional and CI/check scripts do not require it.

`prepare.py` uses the `cryptography` module from the ESP-IDF Python environment
to create the local TLS identity. It copies `index.html`, `src`, `offsets` and
the bundled Relapse files, and stages only the pruned ElNino runtime subset
under `site/elnino/` plus the repo-owned `payload-sender.js` overlay. The
`elnino/` submodule is never edited. `elnino.lock.json` records the submodule
commit and hashes of the 29 staged ElNino files; `payloads.py` writes the same
commit and the payload pins to `payloads/payloads.lock.json`. Both locks are
packaged with each release. `payloads.py` fetches upstream releases and pins
tag/size/SHA-256 in the lock; `prepare.py` refuses to stage a payload that
disagrees with it. The static site, ElNino files and payloads share the `web`
SPIFFS partition, and staging refuses to exceed 70 % of it.

Generated site, certificate keys, SDK config, build products and packages are
Git-ignored. The merged image and ZIP are written under `dist/`. For an
out-of-tree build, pass its directory to `tools/package.py`.

## Host checks

Run the check gate from the repository root:

```bash
bash tools/check.sh
```

It compiles and runs the standalone DNS parser and payload relay C tests,
syntax-checks Python tools, runs the Python unit tests, and checks that the
root README bundled-versions block matches `payloads/payloads.lock.json`. No
board is needed. After flashing, still verify DHCP, DNS, HTTPS, ELF downloads
and R2/ElNino payload delivery on physical hardware; a successful build alone
cannot verify Wi-Fi range, power, TLS acceptance or exploit success.
