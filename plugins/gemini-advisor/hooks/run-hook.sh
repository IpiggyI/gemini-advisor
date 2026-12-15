#!/bin/sh
hook="$1"
case "$hook" in
  session-start) label="session start"; fail_open="{}" ;;
  plan-gate) label="plan gate"; fail_open='{"decision":"allow"}' ;;
  edit-gate) label="edit gate"; fail_open='{"decision":"allow"}' ;;
  read-gate) label="read gate"; fail_open='{"decision":"allow"}' ;;
  command-gate) label="command gate"; fail_open='{"decision":"allow"}' ;;
  receipt-gate) label="receipt gate"; fail_open='{"decision":"allow"}' ;;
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

find_python() {
  if python3 -c 'import sys; sys.exit(0 if sys.version_info[0] >= 3 else 1)' </dev/null >/dev/null 2>&1; then
    printf '%s' python3
    return 0
  elif python -c 'import sys; sys.exit(0 if sys.version_info[0] >= 3 else 1)' </dev/null >/dev/null 2>&1; then
    printf '%s' python
    return 0
  fi
  return 1
}

if [ "$hook" = "command-gate" ]; then
  payload=""
  nl="
"
  while IFS= read -r line; do
    payload="${payload}${line}${nl}"
  done
  if [ -n "$line" ]; then
    payload="${payload}${line}"
  fi
  case "$payload" in
    *run-codex.mjs*|*dispatch.mjs*|*wait-receipt.mjs*|*[Cc][Oo][Mm][Mm][Ii][Tt]*|*[Pp][Uu][Ss][Hh]*)
      ;;
    *)
      printf '%s\n' '{"decision":"allow"}'
      exit 0
      ;;
  esac
  if py_bin=$(find_python); then
    printf '%s' "$payload" | "$py_bin" -X utf8 "$script"
    exit $?
  fi
  printf '%s\n' "gemini-advisor $label skipped: python runtime missing (fail open)" >&2
  printf '%s\n' "$fail_open"
  exit 0
fi

if py_bin=$(find_python); then
  exec "$py_bin" -X utf8 "$script"
fi

printf '%s\n' "gemini-advisor $label skipped: python runtime missing (fail open)" >&2
printf '%s\n' "$fail_open"
