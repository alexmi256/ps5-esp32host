"""Stage this repository's static site and generate a local TLS identity.

The PS5 payloads that come from third-party releases are pinned in
``payloads/payloads.lock.json``; staging refuses to run if the files on disk do
not match that lock, so every image can be traced to exact upstream releases.
Refresh them with ``python tools/payloads.py`` before building.

The ElNino submodule is pruned to its runtime files and its pinned commit and
staged file hashes are recorded in ``elnino.lock.json``. Repo-owned overlay
files are staged into the ElNino tree (and the staged ``src/main.js`` is
patched) without modifying the submodule.
"""
import argparse
import hashlib
import ipaddress
import json
import string
import subprocess
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
PAYLOADS = ["elfldr-ps5-1360.elf", "kexp_2026_05_25.bin", "hello_world.elf",
            "shadowmountplus.elf", "kstuff.elf"]
# Payloads fetched from upstream releases and pinned by payloads.lock.json.
UPSTREAM = ("shadowmountplus.elf", "kstuff.elf")
VARIANTS = ("full", "noshadowmount")
SHADOWMOUNT_FILE = "shadowmountplus.elf"
SITE_BUDGET_FRACTION = 0.70
ELNINO_LOGO_LINE = b'<img class="project-logo" src="project-logo.png" alt="ElNino" />'
ELNINO_EXCLUDED_JS = {
    "src/native/boot.js",
    "src/native/boot.original.js",
    "src/poc/payload.js",
}
# Repo-owned overlay files: source path under firmware/esp32s3 -> staged path.
ELNINO_OVERLAY_FILES = {
    "elnino-overlay/payload-sender.js": "elnino/src/payload-sender.js",
}
ELNINO_MAIN_JS = "elnino/src/main.js"
ELNINO_MAIN_LOAD_ANCHOR = b"await load_script('src/userland.js');"
ELNINO_MAIN_SUCCESS_ANCHOR = b"logger.info(`pid = ${result.verdict}`);"
# Upstream 379cc72/eb72762/8f31ebd/c8f63be auto-loads Payload Manager from
# raw.githubusercontent.com via a top-level navigation. This offline ESP32 host
# suppresses that block.
ELNINO_MAIN_PLDMGR_ANCHOR = b"raw.githubusercontent.com/BreadJS/elnino"
ELNINO_OVERLAY_AUTO_PAYLOADS_ANCHOR = (
    b"const ELNINO_AUTO_PAYLOADS = ['kstuff.elf', 'shadowmountplus.elf'];"
)
ELNINO_OVERLAY_AUTO_PAYLOADS_NOSHADOW = (
    b"const ELNINO_AUTO_PAYLOADS = ['kstuff.elf'];"
)


def validate_variant(variant):
    if variant not in VARIANTS:
        raise SystemExit(f"Unknown firmware variant {variant!r}; expected one of: "
                         + ", ".join(VARIANTS))
    return variant


def web_partition_bytes(project=None):
    project = PROJECT if project is None else project
    for line in (project / "partitions.csv").read_text(encoding="utf-8").splitlines():
        fields = [field.strip() for field in line.split(",")]
        if len(fields) >= 5 and fields[0] == "web":
            return int(fields[4], 0)
    raise SystemExit("partitions.csv has no 'web' partition")


def variant_upstream(variant="full"):
    validate_variant(variant)
    return tuple(name for name in UPSTREAM
                 if not (variant == "noshadowmount" and name == SHADOWMOUNT_FILE))


def payload_lock(repo=None, variant="full"):
    repo = REPO if repo is None else repo
    lock_file = repo / "payloads" / "payloads.lock.json"
    if not lock_file.is_file():
        raise SystemExit("Missing payloads/payloads.lock.json. Run "
                         "'python tools/payloads.py' to fetch the bundled PS5 payloads.")
    lock = json.loads(lock_file.read_text(encoding="utf-8"))
    entries = {entry["file"]: entry for entry in lock.get("payloads", [])}
    missing = [name for name in variant_upstream(variant) if name not in entries]
    if missing:
        raise SystemExit("payloads.lock.json does not pin " + ", ".join(missing)
                         + "; rerun tools/payloads.py")
    return entries


def elnino_sources(elnino):
    index = elnino / "index.html"
    if not index.is_file() or index.is_symlink():
        raise SystemExit("Missing elnino/index.html; initialize the ElNino submodule "
                         "(git submodule update --init elnino).")
    sources = [index, elnino / "styles.css", elnino / "elfldr.elf"]
    for path in sorted((elnino / "src").rglob("*.js")):
        if path.relative_to(elnino).as_posix() in ELNINO_EXCLUDED_JS:
            continue
        sources.append(path)
    return sources


def elnino_overlay_paths(project):
    return [(project / source, Path(staged))
            for source, staged in ELNINO_OVERLAY_FILES.items()]


def source_paths(repo, project=None, variant="full"):
    validate_variant(variant)
    project = repo / "firmware" / "esp32s3" if project is None else project
    sources = [repo / "index.html"]
    for folder in ("src", "offsets"):
        sources.extend(sorted((repo / folder).rglob("*.js")))
    for name in PAYLOADS:
        if variant == "noshadowmount" and name == SHADOWMOUNT_FILE:
            continue
        sources.append(repo / "payloads" / name)
    sources.extend(elnino_sources(repo / "elnino"))
    sources.extend(source for source, _ in elnino_overlay_paths(project))
    return sources


def staged_relative(path, repo, project=None):
    project = repo / "firmware" / "esp32s3" if project is None else project
    for source, staged in elnino_overlay_paths(project):
        if path == source:
            return staged
    return path.relative_to(repo)


def elnino_commit(elnino):
    try:
        result = subprocess.run(["git", "-C", str(elnino), "rev-parse", "HEAD"],
                                check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit("Cannot read the ElNino commit; initialize the ElNino "
                         "submodule (git submodule update --init elnino).") from exc
    commit = result.stdout.strip()
    if len(commit) != 40 or any(char not in string.hexdigits for char in commit):
        raise SystemExit("Invalid ElNino commit from git: " + commit)
    return commit


def strip_elnino_logo(data):
    lines = data.splitlines(keepends=True)
    matching = [index for index, line in enumerate(lines)
                if line.strip() == ELNINO_LOGO_LINE]
    if len(matching) != 1:
        raise SystemExit("Expected exactly one ElNino logo line in elnino/index.html; "
                         "upstream layout changed.")
    del lines[matching[0]]
    return b"".join(lines)


def patch_elnino_main(data):
    """Patch the staged ElNino main.js to load and call the payload sender."""
    lines = data.splitlines(keepends=True)

    def find_line(anchor, label):
        matches = [index for index, line in enumerate(lines)
                   if line.strip() == anchor]
        if len(matches) != 1:
            raise SystemExit(f"Expected exactly one {label} line in "
                             "elnino/src/main.js; upstream layout changed.")
        return matches[0]

    load_index = find_line(ELNINO_MAIN_LOAD_ANCHOR,
                           "load_script('src/userland.js')")
    success_index = find_line(ELNINO_MAIN_SUCCESS_ANCHOR,
                              "pid = result.verdict logger")
    pldmgr_matches = [index for index, line in enumerate(lines)
                      if ELNINO_MAIN_PLDMGR_ANCHOR in line]
    if len(pldmgr_matches) != 1:
        raise SystemExit("Expected exactly one upstream Payload Manager autoload "
                         "line in elnino/src/main.js; upstream layout changed.")
    if pldmgr_matches[0] <= success_index:
        raise SystemExit("Upstream Payload Manager autoload line is not after "
                         "the jailbreak success line in elnino/src/main.js; "
                         "upstream layout changed.")

    def added_line(index, statement):
        line = lines[index]
        body = line.rstrip(b"\r\n")
        eol = line[len(body):] or b"\n"
        indent = body[:len(body) - len(body.lstrip(b" \t"))]
        return indent + statement + eol

    load_line = added_line(load_index,
                           b"await load_script('src/payload-sender.js');")
    call_lines = [
        added_line(success_index, b"await elnino_send_payloads();"),
        added_line(success_index,
                   b"// Offline ESP32 host: skip upstream Payload Manager autoload"),
        added_line(success_index,
                   b"// (raw.githubusercontent.com is unreachable); keep our relay overlay active."),
        added_line(success_index, b"return;"),
    ]
    patched = []
    for index, line in enumerate(lines):
        patched.append(line)
        if index == load_index:
            patched.append(load_line)
        if index == success_index:
            patched.extend(call_lines)
    return b"".join(patched)


def patch_elnino_overlay_auto_payloads(data):
    """Limit the staged overlay auto-send list to kstuff for this variant."""
    lines = data.splitlines(keepends=True)
    matches = [index for index, line in enumerate(lines)
               if line.strip() == ELNINO_OVERLAY_AUTO_PAYLOADS_ANCHOR]
    if len(matches) != 1:
        raise SystemExit("Expected exactly one ELNINO_AUTO_PAYLOADS line in "
                         "the staged payload-sender overlay; repo overlay changed.")
    index = matches[0]
    line = lines[index]
    body = line.rstrip(b"\r\n")
    eol = line[len(body):]
    indent = body[:len(body) - len(body.lstrip(b" \t"))]
    lines[index] = indent + ELNINO_OVERLAY_AUTO_PAYLOADS_NOSHADOW + eol
    return b"".join(lines)


def staged_file_data(path, repo, variant="full", project=None):
    """Return the exact bytes that will be staged for ``path``."""
    validate_variant(variant)
    project = repo / "firmware" / "esp32s3" if project is None else project
    data = path.read_bytes()
    relative = staged_relative(path, repo, project).as_posix()
    if relative == "elnino/index.html":
        data = strip_elnino_logo(data)
    elif relative == ELNINO_MAIN_JS:
        data = patch_elnino_main(data)
    elif relative == "elnino/src/payload-sender.js" and variant == "noshadowmount":
        data = patch_elnino_overlay_auto_payloads(data)
    return data


def prepare(project=None, repo=None, generate_cert=True, variant="full"):
    validate_variant(variant)
    project = PROJECT if project is None else project
    repo = REPO if repo is None else repo
    sources = source_paths(repo, project, variant)
    lock = payload_lock(repo, variant)
    upstream = set(variant_upstream(variant))
    elnino_commit_id = elnino_commit(repo / "elnino")
    staged_sources = []
    size = 0
    for path in sources:
        if not path.is_file() or path.is_symlink():
            raise SystemExit("Missing or symlinked source: " + str(path))
        data = staged_file_data(path, repo, variant=variant, project=project)
        if path.name in upstream:
            pinned = lock[path.name]
            if len(data) != pinned["size"] or hashlib.sha256(data).hexdigest() != pinned["sha256"]:
                raise SystemExit(f"{path.name} does not match its pinned release "
                                 f"{pinned['repo']} {pinned['tag']}; rerun tools/payloads.py")
        if path.suffix == ".elf" and data[:4] != b"\x7fELF":
            raise SystemExit("Invalid ELF: " + str(path))
        relative = staged_relative(path, repo, project)
        if len(relative.as_posix().encode()) + 2 >= 128:
            raise SystemExit("SPIFFS filename too long: " + str(path))
        size += len(data)
        staged_sources.append((path, relative, data))
    # Leave ample filesystem metadata/headroom; firmware is in another partition.
    budget = web_partition_bytes(project) * SITE_BUDGET_FRACTION
    if size > budget:
        raise SystemExit(f"Static files use {size:,} bytes of the {int(budget):,}-byte "
                         "conservative SPIFFS storage budget.")
    stage = project / "site"
    if stage.is_symlink() or stage.resolve().parent != project.resolve():
        raise SystemExit("Unsafe staging directory")
    if stage.exists():
        shutil.rmtree(stage)  # Only the verified, generated project/site directory.
    stage.mkdir()
    manifest = []
    elnino_files = []
    for path, relative, data in staged_sources:
        target = stage / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        entry = {"path": relative.as_posix(), "bytes": len(data),
                 "sha256": hashlib.sha256(data).hexdigest()}
        if path.name in upstream:
            pinned = lock[path.name]
            entry["upstream"] = {key: pinned[key] for key in
                                 ("label", "repo", "tag", "asset", "release_url")}
        manifest.append(entry)
        if relative.parts[0] == "elnino":
            elnino_files.append({key: entry[key] for key in ("path", "bytes", "sha256")})
    (project / "build-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    overlay_paths = set(ELNINO_OVERLAY_FILES.values())
    overlay_files = [entry for entry in elnino_files
                     if entry["path"] in overlay_paths]
    elnino_lock = {"commit": elnino_commit_id,
                   "files": sorted(elnino_files, key=lambda entry: entry["path"]),
                   "overlay_files": sorted(overlay_files,
                                           key=lambda entry: entry["path"])}
    (project / "elnino.lock.json").write_text(json.dumps(elnino_lock, indent=2) + "\n")
    versions = ", ".join(
        f"{lock[name]['label']} {lock[name]['tag']}" for name in variant_upstream(variant)
    )
    print(f"Variant {variant}: staged {len(staged_sources)} files, {size:,} bytes of the "
          f"{int(budget):,}-byte SPIFFS site budget ({size / budget:.0%}). "
          f"Bundled payloads: {versions}. Certificate ready.")
    if generate_cert:
        generate_certificate(project)


def generate_certificate(project=None):
    project = PROJECT if project is None else project
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    certs = project / "certs"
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


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=VARIANTS, default="full",
                        help="firmware variant to stage (default: full)")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()
    prepare(variant=args.variant)
