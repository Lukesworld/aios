set -eu
source tools/retry.sh
fetch_secondary() (
  tmp=$(mktemp "$RUNNER_TEMP/.fb.XXXXXX") || exit 1
  trap 'rm -f "$tmp"' EXIT
  curl --max-filesize 5500000000 -fsSL --connect-timeout 20 --max-time 600 -o "$tmp" "$FALLBACK_URL" &&
    [[ $(head -c 4 "$tmp") == GGUF && $(stat -c%s "$tmp") -gt 4000000000 ]] &&
    { [[ -z "${FALLBACK_SHA256:-}" ]] || [[ $FALLBACK_SHA256 =~ ^[a-f0-9]{64}$ && $(sha256sum "$tmp" | cut -d" " -f1) == "$FALLBACK_SHA256" ]]; } &&
    mv "$tmp" "$RUNNER_TEMP/$FALLBACK_FILE"
)
retry fetch_secondary >/dev/null 2>&1
