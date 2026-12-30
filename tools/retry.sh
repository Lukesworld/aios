# Source from Bash. Only retry operations safe to repeat.
retry() {
  local attempt status
  for attempt in 1 2 3; do
    if "$@"; then return 0; else status=$?; fi
    if (( attempt < 3 )); then sleep "$(( (1 << attempt) + RANDOM % 3 ))"; fi
  done
  return "$status"
}
