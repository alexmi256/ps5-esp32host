# PS5 ESP32 Host — Relapse and ElNino

A standalone Wi-Fi host for the **Relapse** and **ElNino** PS5 exploit chains,
built for the **ESP32-S3-WROOM-1 N16R8** (16 MB flash, 8 MB octal PSRAM).

The ESP32 serves both exploit sites and their payload files; the exploit itself
runs on the PS5. No Raspberry Pi, Docker, or computer web server is required
after flashing.

## Supported firmware

| Exploit | PS5 firmware |
| --- | --- |
| Relapse | 7.00 through 13.60 |
| ElNino | 14.00, 14.10, 14.20, 14.22, 14.23, 14.40, 14.42 |

The homepage inspects the PS5 browser's user agent and redirects any **14.x**
console to `/elnino/`. Relapse serves 7.00–13.60; other 14.x versions land on
ElNino's unsupported page. ElNino is hosted from the pinned
[BreadJS/elnino](https://github.com/BreadJS/elnino) submodule by BreadJS,
Ascend and GK1899.

## Download and flash

Ready-to-flash images are on the
[Releases page](https://github.com/alexmi256/ps5-esp32host/releases). Every
published release contains the full image and the no-ShadowMountPlus variant.

| Asset | Use |
| --- | --- |
| `ps5-host-n16r8.zip` | Full image package; extract and run `py flash.py --port COM5` (recommended) |
| `ps5-host-n16r8.bin` | Complete 16 MB image for `esptool`/ESP-IDF at offset `0x0` |
| `SHA256SUMS` | Check the full image with `sha256sum -c SHA256SUMS` |
| `payloads.lock.json` | Exact upstream payload releases and ElNino commit baked into the build |
| `elnino.lock.json` | ElNino commit and hashes of its staged runtime files |
| `ps5-host-n16r8-noshadowmount.zip` | No-ShadowMountPlus variant package |
| `ps5-host-n16r8-noshadowmount.bin` | Complete no-ShadowMountPlus image at offset `0x0` |
| `SHA256SUMS-noshadowmount` | Check the variant image and zip |

### Flash steps

1. Download `ps5-host-n16r8.zip` from the newest release and extract it.
2. Install Python 3 if needed, then connect the board with a USB **data** cable
   (preferably its UART connector).
3. Open PowerShell in the extracted folder and run:

   ```powershell
   py -m pip install "esptool>=4.8,<5"
   py flash.py --port COM5
   ```

   Replace `COM5` with the port from **Device Manager → Ports (COM & LPT)**.
   The script verifies the checksum and 16 MB flash before writing.
4. Press **RESET** after flashing and keep the board powered by USB.

If connection fails, hold **BOOT**, tap **RESET**, release **BOOT**, then retry.
For transfer errors use `--baud 115200`. Do not use this firmware on other
ESP32 variants or different flash/PSRAM layouts. See
[FLASHING.md](firmware/esp32s3/FLASHING.md) for the full guide and
troubleshooting.

![Successful ESP32-S3 firmware write and verification](firmware/esp32s3/docs/flash-success.png)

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

Open **User's Guide** on the PS5 and proceed past the local certificate prompt
if one appears. If automatic DNS does not work, set `192.168.4.1` as primary
DNS. The hotspot has no Internet connection, so an Internet/PSN test can fail
while local hosting works.

## Payload delivery

On **Relapse** (7.00–13.60), after the exploit starts the ELF loader, press
**R2** to send `kstuff.elf`, then `shadowmountplus.elf`.

On **ElNino** (14.x), delivery is automatic (new/experimental) after
**Jailbreak complete**: wait 15 seconds, send `kstuff.elf`, wait for the relay
to finish, wait 10 seconds, then send `shadowmountplus.elf`.

`hello_world.elf` stays bundled for manual diagnostics only. nanoDNS is not
bundled or sent. The automatic sender is new and should be validated on a real
14.x console; exploit support ranges do not guarantee compatibility or a
successful run. Reload or reboot the console if the exploit stalls or crashes.
See [PAYLOAD-DELIVERY.md](docs/PAYLOAD-DELIVERY.md) for sequence timing, relay
endpoints, framing and network details.

## Bundled versions

These values are synced from
[`payloads/payloads.lock.json`](payloads/payloads.lock.json) by
`firmware/esp32s3/tools/update_doc_versions.py`. `hello_world.elf` is a
committed diagnostic payload, not auto-sent.

<!-- bundled-versions:start -->
| Component | Version / commit | Upstream |
| --- | --- | --- |
| ElNino | [`c8f63be`](https://github.com/BreadJS/elnino/commit/c8f63be06bd127b2af18460a9482a6ba1ca77199) | [BreadJS/elnino](https://github.com/BreadJS/elnino) |
| ElKerninoStuff (`kstuff.elf`) | [`v0.2.0`](https://github.com/Fenix46/kstuff-ng-14.xx/releases/tag/v0.2.0) | [Fenix46/kstuff-ng-14.xx](https://github.com/Fenix46/kstuff-ng-14.xx) |
| ShadowMountPlus (`shadowmountplus.elf`) | [`1.7beta14a`](https://github.com/drakmor/ShadowMountPlus/releases/tag/1.7beta14a) | [drakmor/ShadowMountPlus](https://github.com/drakmor/ShadowMountPlus) |
<!-- bundled-versions:end -->

## No-ShadowMountPlus variant

Every full release also includes a **no-ShadowMountPlus** variant built from
the same commit and payload pins: `ps5-host-n16r8-noshadowmount.zip`,
`ps5-host-n16r8-noshadowmount.bin` and `SHA256SUMS-noshadowmount`. It omits
ShadowMountPlus from the image and makes ElNino auto-send only kstuff. See
[DEVELOPMENT.md](docs/DEVELOPMENT.md) for local/workflow variant builds.

## Troubleshooting

From a computer joined to `PS5-Host`, open `http://192.168.4.1/status`, or run:

```powershell
nslookup manuals.playstation.net 192.168.4.1
curl.exe -k https://192.168.4.1/
```

DNS should return `192.168.4.1`. If the hotspot is absent, press RESET without
holding BOOT and check USB power. Serial logs use the native USB Serial/JTAG
connection at 115200 baud. More help is in
[FLASHING.md](firmware/esp32s3/FLASHING.md).

## Documentation

- [FLASHING.md](firmware/esp32s3/FLASHING.md) — flashing, connecting and
  troubleshooting for end users.
- [docs/PAYLOAD-DELIVERY.md](docs/PAYLOAD-DELIVERY.md) — relay protocol,
  ElNino overlay timing, nanoDNS and network behavior.
- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) — source builds, `just` recipes,
  tests, staging, pin updates, release automation and custom builds.
- [firmware/esp32s3/README.md](firmware/esp32s3/README.md) — ESP-IDF project
  specifics and source-build commands.

## Credits and license

This repository packages the Relapse exploit for ESP32 hosting. Original
project: [ntfargo/Relapse-Exploit](https://github.com/ntfargo/Relapse-Exploit).
It also bundles ElNino from [BreadJS/elnino](https://github.com/BreadJS/elnino),
by BreadJS, Ascend and GK1899. See [LICENSE](LICENSE).
