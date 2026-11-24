#!/bin/sh
hook="$1"
case "$hook" in
  route-gate) label="route gate" ;;
  receipt-gate) label="receipt gate" ;;
  *)
    printf '%s\n' "gemini-advisor unknown hook $hook (fail open)" >&2
    printf '%s\n' '{"decision":"allow"}'
    exit 0
    ;;
esac

script_dir="${0%/*}"
if [ "$script_dir" = "$0" ]; then
  script_dir="."
fi
script="$script_dir/$hook.py"

if python3 -c 'import sys; sys.exit(0 if sys.version_info[0] >= 3 else 1)' </dev/null >/dev/null 2>&1; then
  exec python3 -X utf8 "$script"
elif python -c 'import sys; sys.exit(0 if sys.version_info[0] >= 3 else 1)' </dev/null >/dev/null 2>&1; then
  exec python -X utf8 "$script"
fi

printf '%s\n' "gemini-advisor $label skipped: python runtime missing (fail open)" >&2
printf '%s\n' '{"decision":"allow"}'
