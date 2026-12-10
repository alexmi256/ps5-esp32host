"""Stage this repository's static site and generate a local TLS identity.

The PS5 payloads that come from third-party releases are pinned in
``payloads/payloads.lock.json``; staging refuses to run if the files on disk do
not match that lock, so every image can be traced to exact upstream releases.
Refresh them with ``python tools/payloads.py`` before building.
"""
import hashlib
import ipaddress
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
PAYLOADS = ["elfldr-ps5-1360.elf", "kexp_2026_05_25.bin", "nanodns.elf",
            "shadowmountplus.elf", "kstuff.elf"]
# Payloads fetched from upstream releases and pinned by payloads.lock.json.
UPSTREAM = ("nanodns.elf", "shadowmountplus.elf", "kstuff.elf")
LOCK = REPO / "payloads" / "payloads.lock.json"
SITE_BUDGET_FRACTION = 0.70


def web_partition_bytes():
    for line in (PROJECT / "partitions.csv").read_text(encoding="utf-8").splitlines():
        fields = [field.strip() for field in line.split(",")]
        if len(fields) >= 5 and fields[0] == "web":
            return int(fields[4], 0)
    raise SystemExit("partitions.csv has no 'web' partition")


def payload_lock():
    if not LOCK.is_file():
        raise SystemExit("Missing payloads/payloads.lock.json. Run "
                         "'python tools/payloads.py' to fetch the bundled PS5 payloads.")
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    entries = {entry["file"]: entry for entry in lock.get("payloads", [])}
    missing = [name for name in UPSTREAM if name not in entries]
    if missing:
        raise SystemExit("payloads.lock.json does not pin " + ", ".join(missing)
                         + "; rerun tools/payloads.py")
    return entries


def prepare():
    lock = payload_lock()
    sources = [REPO / "index.html"]
    for folder in ("src", "offsets"):
        sources.extend(sorted((REPO / folder).rglob("*.js")))
    sources.extend(REPO / "payloads" / name for name in PAYLOADS)
    size = 0
    for path in sources:
        if not path.is_file() or path.is_symlink():
            raise SystemExit("Missing or symlinked source: " + str(path))
        data = path.read_bytes()
        if path.name in UPSTREAM:
            pinned = lock[path.name]
            if len(data) != pinned["size"] or hashlib.sha256(data).hexdigest() != pinned["sha256"]:
                raise SystemExit(f"{path.name} does not match its pinned release "
                                 f"{pinned['repo']} {pinned['tag']}; rerun tools/payloads.py")
        if path.suffix == ".elf" and data[:4] != b"\x7fELF":
            raise SystemExit("Invalid ELF: " + str(path))
        if len(path.relative_to(REPO).as_posix().encode()) + 2 >= 128:
            raise SystemExit("SPIFFS filename too long: " + str(path))
        size += len(data)
    # Leave ample filesystem metadata/headroom; firmware is in another partition.
    budget = web_partition_bytes() * SITE_BUDGET_FRACTION
    if size > budget:
        raise SystemExit(f"Static files use {size:,} bytes of the {int(budget):,}-byte "
                         "conservative SPIFFS storage budget.")
    stage = PROJECT / "site"
    if stage.is_symlink() or stage.resolve().parent != PROJECT.resolve():
        raise SystemExit("Unsafe staging directory")
    if stage.exists():
        shutil.rmtree(stage)  # Only the verified, generated project/site directory.
    stage.mkdir()
    manifest = []
    for path in sources:
        relative = path.relative_to(REPO)
        target = stage / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        entry = {"path": relative.as_posix(), "bytes": path.stat().st_size,
                 "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        if path.name in UPSTREAM:
            pinned = lock[path.name]
            entry["upstream"] = {key: pinned[key] for key in
                                 ("label", "repo", "tag", "asset", "release_url")}
        manifest.append(entry)
    (PROJECT / "build-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    versions = ", ".join(f"{lock[name]['label']} {lock[name]['tag']}" for name in UPSTREAM)
    print(f"Staged {len(sources)} files, {size:,} bytes of the {int(budget):,}-byte "
          f"SPIFFS site budget ({size / budget:.0%}). Bundled payloads: {versions}. "
          "Certificate ready.")
    generate_certificate()


def generate_certificate():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    certs = PROJECT / "certs"
    certs.mkdir(exist_ok=True)
    key_file, cert_file = certs / "server.key", certs / "server.crt"
    if key_file.exists() and cert_file.exists():
        return
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "manuals.playstation.net")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=3650))
            .add_extension(x509.SubjectAlternativeName([
                x509.DNSName("manuals.playstation.net"), x509.DNSName("ps5.host"),
                x509.IPAddress(ipaddress.ip_address("192.168.4.1"))]), critical=False)
            .sign(key, hashes.SHA256()))
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                         serialization.PrivateFormat.TraditionalOpenSSL,
                         serialization.NoEncryption()))
    key_file.chmod(0o600)
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


if __name__ == "__main__":
    prepare()
