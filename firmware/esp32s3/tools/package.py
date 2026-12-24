"""Merge a successful ESP-IDF build into a single USB-flashable image."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
VARIANTS = ("full", "noshadowmount")
SHADOWMOUNT_FILE = "shadowmountplus.elf"


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", nargs="?", default=str(PROJECT / "build"),
                        help="ESP-IDF build directory (default: firmware/esp32s3/build)")
    parser.add_argument("--variant", choices=VARIANTS, default="full",
                        help="firmware variant to package (default: full)")
    return parser.parse_args(argv)


def write_payload_lock(lock: Path, target: Path, variant: str) -> None:
    if variant not in VARIANTS:
        raise SystemExit(f"Unknown firmware variant {variant!r}; expected one of: "
                         + ", ".join(VARIANTS))
    if variant == "full":
        shutil.copyfile(lock, target)
        return
    data = json.loads(lock.read_text(encoding="utf-8"))
    entries = data.get("payloads")
    if not isinstance(entries, list):
        raise SystemExit("payloads.lock.json must contain a payloads list")
    filtered = [
        entry for entry in entries
        if not (isinstance(entry, dict) and entry.get("file") == SHADOWMOUNT_FILE)
    ]
    if len(filtered) == len(entries):
        raise SystemExit(f"payloads.lock.json has no {SHADOWMOUNT_FILE} entry to omit "
                         f"for the {variant} variant.")
    data["payloads"] = filtered
    data["payload_bytes"] = sum(
        int(entry.get("size", 0)) for entry in filtered if isinstance(entry, dict)
    )
    target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def package(build=None, variant="full"):
    if variant not in VARIANTS:
        raise SystemExit(f"Unknown firmware variant {variant!r}; expected one of: "
                         + ", ".join(VARIANTS))
    project = PROJECT
    build = project / "build" if build is None else Path(build).resolve()
    dist = project / "dist"
    dist.mkdir(exist_ok=True)
    config = json.loads((build / "flasher_args.json").read_text())
    image = dist / "ps5-host-n16r8.bin"
    settings = config["flash_settings"]
    if settings["flash_size"] != "16MB" or config["extra_esptool_args"]["chip"] != "esp32s3":
        raise SystemExit("This packager requires an ESP32-S3 / 16 MB build.")
    args = [sys.executable, "-m", "esptool", "--chip", "esp32s3", "merge_bin",
            "--output", str(image), "--flash_mode", settings["flash_mode"],
            "--flash_freq", settings["flash_freq"], "--flash_size", settings["flash_size"]]
    for offset, filename in sorted(config["flash_files"].items(), key=lambda item: int(item[0], 16)):
        args.extend([offset, str(build / filename)])
    subprocess.run(args, check=True)
    if image.stat().st_size > 16 * 1024 * 1024:
        raise SystemExit("Merged image exceeds 16 MB.")
    checksum = hashlib.sha256(image.read_bytes()).hexdigest()
    (dist / "SHA256SUMS").write_text(f"{checksum}  {image.name}\n", encoding="ascii")
    shutil.copyfile(project / "tools" / "flash.py", dist / "flash.py")
    shutil.copyfile(project / "build-manifest.json", dist / "build-manifest.json")
    shutil.copyfile(project / "FLASHING.md", dist / "FLASHING.md")
    members = [image.name, "SHA256SUMS", "flash.py", "build-manifest.json", "FLASHING.md"]
    # The locks record the exact upstream releases and ElNino commit baked in.
    lock = project.parents[1] / "payloads" / "payloads.lock.json"
    if not lock.is_file():
        raise SystemExit("Missing payloads/payloads.lock.json; run tools/payloads.py first.")
    write_payload_lock(lock, dist / "payloads.lock.json", variant)
    members.append("payloads.lock.json")
    elnino_lock = project / "elnino.lock.json"
    if not elnino_lock.is_file():
        raise SystemExit("Missing elnino.lock.json; run tools/prepare.py first.")
    shutil.copyfile(elnino_lock, dist / "elnino.lock.json")
    members.append("elnino.lock.json")
    # Explicit members keep reruns from including an earlier archive inside itself.
    with zipfile.ZipFile(dist / "ps5-host-n16r8.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name in members:
            archive.write(dist / name, name)
    print(f"Variant: {variant}\nFirmware: {image}\nSHA256: {checksum}")


def main(argv=None) -> int:
    args = parse_args(argv)
    package(args.build, args.variant)
    return 0


if __name__ == "__main__":
    sys.exit(main())
