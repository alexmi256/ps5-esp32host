#!/usr/bin/env bash
set -eu

cd "$(dirname "$0")/.."

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

echo "==> DNS parser unit test"
cc -std=c11 -Wall -Wextra -Werror \
    firmware/esp32s3/main/dns.c firmware/esp32s3/tests/test_dns.c \
    -I firmware/esp32s3/main -o "$tmp/test-ps5-dns"
"$tmp/test-ps5-dns"

echo "==> Payload relay helper unit test"
cc -std=c11 -Wall -Wextra -Werror \
    firmware/esp32s3/main/payload_relay.c firmware/esp32s3/tests/test_payload_relay.c \
    -I firmware/esp32s3/main -o "$tmp/test-ps5-payload-relay"
"$tmp/test-ps5-payload-relay"

echo "==> Python syntax check"
for file in firmware/esp32s3/tools/*.py; do
    python3 -m py_compile "$file"
done

echo "==> README bundled versions check"
python3 firmware/esp32s3/tools/update_doc_versions.py --check

echo "==> Python unit tests"
status=0
python3 -m unittest discover -s firmware/esp32s3/tests -p 'test_*.py' || status=$?
case "$status" in
    0) ;;
    5) echo "No Python tests discovered." ;;
    *) exit "$status" ;;
esac
