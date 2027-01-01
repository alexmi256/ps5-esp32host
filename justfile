# Developer recipes for the PS5 ESP32 host. Run `just --list` to see recipes.
set shell := ["bash", "-euo", "pipefail", "-c"]

# List available recipes.
default:
    @just --list

# Run the local check gate (C tests, Python syntax checks and unit tests).
check:
    bash tools/check.sh

# Report whether ElNino, ElKerninoStuff or ShadowMountPlus have newer updates.
check-updates:
    @python3 firmware/esp32s3/tools/check_updates.py

# Refresh bundled payloads, payloads/payloads.lock.json and README versions.
payloads *args:
    @cd firmware/esp32s3 && python3 tools/payloads.py {{args}} && python3 tools/update_doc_versions.py

# Update ElNino submodule, payload pins and README versions (no commit/push).
update:
    @set -euo pipefail; \
    git submodule update --init elnino; \
    git -C elnino fetch --quiet origin main; \
    git -C elnino checkout --quiet --detach FETCH_HEAD; \
    echo "ElNino worktree updated to $(git -C elnino rev-parse --short HEAD) (upstream main; not committed)."; \
    cd firmware/esp32s3; \
    python3 tools/payloads.py; \
    python3 tools/update_doc_versions.py; \
    echo "Payload lock, ELFs and README bundled versions refreshed (not committed)."; \
    echo "Next steps: bash tools/check.sh && git add README.md elnino payloads/payloads.lock.json && git commit -m 'Update upstream pins'"

# Build, package and verify local firmware for variant full or noshadowmount.
build variant="full":
    @set -euo pipefail; \
    case "{{variant}}" in \
      full|noshadowmount) ;; \
      *) echo "ERROR: unknown variant '{{variant}}'; expected full or noshadowmount." >&2; exit 2 ;; \
    esac; \
    if ! command -v idf.py >/dev/null 2>&1; then \
      if [ -n "${IDF_PATH:-}" ] && [ -f "$IDF_PATH/export.sh" ]; then \
        . "$IDF_PATH/export.sh" >/dev/null; \
      fi; \
    fi; \
    if ! command -v idf.py >/dev/null 2>&1; then \
      echo "ERROR: ESP-IDF v5.4.2 environment not found (idf.py is not on PATH)." >&2; \
      echo "Install ESP-IDF v5.4.2 and source its export.sh (or add idf.py to PATH), then retry." >&2; \
      exit 1; \
    fi; \
    bash tools/check.sh; \
    python3 firmware/esp32s3/tools/payloads.py; \
    python3 firmware/esp32s3/tools/update_doc_versions.py; \
    cd firmware/esp32s3; \
    python3 tools/prepare.py --variant "{{variant}}"; \
    idf.py set-target esp32s3; \
    idf.py build; \
    python3 tools/package.py --variant "{{variant}}"; \
    python3 tools/verify_package.py --variant "{{variant}}"

# Dispatch GitHub release; args: kstuff, shadowmountplus, force; --no-wait.
release kstuff="" shadowmountplus="" force="false" *flags:
    @set -euo pipefail; \
    wait=1; \
    kstuff_tag="{{kstuff}}"; \
    shadow_tag="{{shadowmountplus}}"; \
    force_value="{{force}}"; \
    handle_flag() { \
      case "$1" in \
        --no-wait) wait=0 ;; \
        --wait) wait=1 ;; \
        *) echo "ERROR: unknown release option '$1'; supported: --no-wait" >&2; exit 2 ;; \
      esac; \
    }; \
    if [[ "$kstuff_tag" == --* ]]; then handle_flag "$kstuff_tag"; kstuff_tag=""; fi; \
    if [[ "$shadow_tag" == --* ]]; then handle_flag "$shadow_tag"; shadow_tag=""; fi; \
    if [[ "$force_value" == --* ]]; then handle_flag "$force_value"; force_value="false"; fi; \
    for flag in {{flags}}; do handle_flag "$flag"; done; \
    case "$force_value" in \
      true|TRUE|1|yes|YES) force_value=true ;; \
      false|FALSE|0|no|NO|"") force_value=false ;; \
      *) echo "ERROR: force must be true or false (got '$force_value')." >&2; exit 2 ;; \
    esac; \
    if ! command -v gh >/dev/null 2>&1; then \
      echo "ERROR: GitHub CLI (gh) is required to dispatch releases; install gh and authenticate (or set GITHUB_TOKEN)." >&2; \
      exit 1; \
    fi; \
    if [ -n "${GITHUB_TOKEN:-}" ] && [ -z "${GH_TOKEN:-}" ]; then export GH_TOKEN="$GITHUB_TOKEN"; fi; \
    repo="alexmi256/ps5-esp32host"; \
    workflow="build-firmware.yml"; \
    previous="$(gh run list --repo "$repo" --workflow "$workflow" --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId // empty' 2>/dev/null || true)"; \
    inputs=(-f publish=true -f "force=$force_value"); \
    if [ -n "$kstuff_tag" ]; then inputs+=(-f "kstuff=$kstuff_tag"); fi; \
    if [ -n "$shadow_tag" ]; then inputs+=(-f "shadowmountplus=$shadow_tag"); fi; \
    gh workflow run "Build ESP32-S3 firmware" --repo "$repo" --ref main "${inputs[@]}"; \
    run_id=""; \
    for attempt in $(seq 1 30); do \
      run_id="$(gh run list --repo "$repo" --workflow "$workflow" --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId // empty')"; \
      if [ -n "$run_id" ] && [ "$run_id" != "$previous" ]; then break; fi; \
      run_id=""; sleep 2; \
    done; \
    if [ -z "$run_id" ]; then \
      echo "ERROR: dispatched workflow but could not find the new run; check the Actions tab." >&2; \
      exit 1; \
    fi; \
    url="$(gh run view "$run_id" --repo "$repo" --json url --jq .url)"; \
    echo "Release workflow run: $url"; \
    if [ "$wait" -eq 1 ]; then \
      echo "Waiting for run $run_id (pass --no-wait to return after dispatch)..."; \
      gh run watch "$run_id" --repo "$repo" --exit-status; \
    fi

# Remove local build, staging, generated dist and lock artifacts safely.
clean:
    @rm -rf -- firmware/esp32s3/build firmware/esp32s3/site firmware/esp32s3/dist \
      firmware/esp32s3/dist-full firmware/esp32s3/certs firmware/esp32s3/sdkconfig \
      firmware/esp32s3/sdkconfig.old firmware/esp32s3/managed_components \
      firmware/esp32s3/build-manifest.json firmware/esp32s3/elnino.lock.json
    @echo "Removed local build, staging, dist and generated lock artifacts."

# Flash a locally built firmware package to port (default /dev/ttyACM0).
flash port="/dev/ttyACM0" baud="460800":
    @set -euo pipefail; \
    if [ ! -f firmware/esp32s3/dist/flash.py ]; then \
      echo "ERROR: firmware/esp32s3/dist/flash.py not found; run 'just build' first." >&2; \
      exit 1; \
    fi; \
    cd firmware/esp32s3/dist; \
    python3 flash.py --port "{{port}}" --baud "{{baud}}"
