#!/bin/sh
hook="$1"
case "$hook" in
  session-start|judgment-reminder) fail_open='{}' ;;
  receipt-reminder) fail_open='{"decision":"allow"}' ;;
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
if py_bin=$(command -v python3 || command -v python); then
  "$py_bin" -X utf8 "$script_dir/$hook.py" && exit 0
else
  printf '%s\n' "gemini-advisor $hook skipped: python runtime missing (fail open)" >&2
fi
printf '%s\n' "$fail_open"
