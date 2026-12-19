#!/usr/bin/env node

import { realpathSync } from "node:fs";
import { readFile, stat, unlink } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  HEARTBEAT_MS,
  MARKER_STALE_MS,
  SAFE_SPEC_HASH_RE,
  resolveSpecHash,
  STATE_DIR_NAME,
  errorMessage,
  requirePositiveNumber,
  requireString,
} from "./runner-common.mjs";
import { formatReceiptSummary } from "./dispatch.mjs";

const DEFAULT_POLL_MS = 1_000;
const DEFAULT_START_GRACE_MS = 2_000;

function sleep(ms, signal = null) {
  if (signal?.aborted) return Promise.resolve();
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    function onAbort() {
      clearTimeout(timer);
      resolve();
    }
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

async function tryReadReceipt(receiptPath, specHash) {
  let raw;
  try {
    raw = await readFile(receiptPath, "utf8");
  } catch (error) {
    if (error?.code === "ENOENT") return { found: false, receipt: null, parseError: null };
    throw error;
  }
  try {
    const receipt = JSON.parse(raw);
    return {
      found: true,
      receipt,
      summary: formatReceiptSummary(receipt, receiptPath, specHash),
      parseError: null,
    };
  } catch (error) {
    return { found: false, receipt: null, parseError: error };
  }
}

async function readMarkerMeta(markerPath) {
  try {
    const parsed = JSON.parse(await readFile(markerPath, "utf8"));
    return {
      phase: typeof parsed?.phase === "string" ? parsed.phase : "unknown",
      events: Number.isFinite(parsed?.events) ? parsed.events : 0,
    };
  } catch {
    return { phase: "unknown", events: 0 };
  }
}

export async function waitForReceipt({
  specHash,
  cwd,
  timeoutMs = null,
  pollMs = DEFAULT_POLL_MS,
  staleMs = MARKER_STALE_MS,
  startGraceMs = DEFAULT_START_GRACE_MS,
  onHeartbeat = null,
  signal = null,
}) {
  requireString(specHash, "spec_hash", { nonEmpty: true });
  if (!SAFE_SPEC_HASH_RE.test(specHash)) {
    throw new Error("spec_hash must match 8–12 or 64 hexadecimal digits");
  }
  const resolvedCwd = path.resolve(cwd ?? process.cwd());
  const receiptsDir = path.resolve(resolvedCwd, STATE_DIR_NAME, "receipts");
  const runningDir = path.resolve(resolvedCwd, STATE_DIR_NAME, "running");
  const startedAt = Date.now();
  let resolved = await resolveSpecHash(resolvedCwd, specHash);
  while (!resolved) {
    const elapsed = Date.now() - startedAt;
    if (signal?.aborted) return { status: "aborted", exitCode: 1, error: `wait aborted for ${specHash}` };
    if (timeoutMs !== null && elapsed >= timeoutMs) {
      return { status: "timed_out", exitCode: 124, error: `timed out waiting for ${specHash}` };
    }
    if (elapsed >= startGraceMs) {
      return { status: "missing", exitCode: 1, error: `neither receipt nor running marker exists for ${specHash} under ${resolvedCwd}` };
    }
    await sleep(Math.min(pollMs, startGraceMs - elapsed, (timeoutMs ?? Infinity) - elapsed), signal);
    resolved = await resolveSpecHash(resolvedCwd, specHash);
  }
  specHash = resolved;
  const receiptPath = path.join(receiptsDir, `${specHash}.json`);
  const markerPath = path.join(runningDir, `${specHash}.json`);
  let lastHeartbeatAt = startedAt;
  let sawMarker = false;
  let lastParseError = null;

  for (;;) {
    if (signal?.aborted) {
      return {
        status: "aborted",
        exitCode: 1,
        error: `wait aborted while waiting for receipt ${specHash}`,
        receiptPath,
      };
    }
    const firstCheck = await tryReadReceipt(receiptPath, specHash);
    if (firstCheck.found) {
      await unlink(markerPath).catch(() => {});
      return {
        status: "completed",
        exitCode: 0,
        summary: firstCheck.summary,
        receiptPath,
      };
    }
    if (firstCheck.parseError) {
      lastParseError = firstCheck.parseError;
    }

    let markerStat = null;
    try {
      markerStat = await stat(markerPath);
    } catch (error) {
      if (error?.code !== "ENOENT") throw error;
    }

    const now = Date.now();
    const elapsedMs = now - startedAt;

    if (markerStat !== null) {
      sawMarker = true;
      const staleAgeMs = now - markerStat.mtimeMs;
      if (staleAgeMs >= staleMs) {
        const recheck = await tryReadReceipt(receiptPath, specHash);
        if (recheck.found) {
          await unlink(markerPath).catch(() => {});
          return {
            status: "completed",
            exitCode: 0,
            summary: recheck.summary,
            receiptPath,
          };
        }
        return {
          status: "stale",
          exitCode: 2,
          error: `running marker stale (${Math.round(staleAgeMs / 1000)}s without refresh >= ${Math.round(staleMs / 1000)}s) and no receipt exists at ${receiptPath}`,
          receiptPath,
        };
      }

      if (now - lastHeartbeatAt >= HEARTBEAT_MS) {
        lastHeartbeatAt = now;
        if (typeof onHeartbeat === "function") {
          const meta = await readMarkerMeta(markerPath);
          onHeartbeat({
            elapsedSec: Math.floor(elapsedMs / 1000),
            phase: meta.phase,
            events: meta.events,
          });
        }
      }
    } else if (sawMarker) {
      await sleep(Math.min(pollMs, 250), signal);
      const finalCheck = await tryReadReceipt(receiptPath, specHash);
      if (finalCheck.found) {
        return {
          status: "completed",
          exitCode: 0,
          summary: finalCheck.summary,
          receiptPath,
        };
      }
      return {
        status: "stale",
        exitCode: 2,
        error: `running marker vanished without producing receipt for ${specHash}`,
        receiptPath,
      };
    } else {
      if (timeoutMs !== null && elapsedMs >= timeoutMs) {
        return {
          status: "timed_out",
          exitCode: 124,
          error: `timed out after ${Math.round(timeoutMs / 1000)}s waiting for receipt ${specHash}`,
          receiptPath,
        };
      }
      if (elapsedMs >= startGraceMs) {
        return {
          status: "missing",
          exitCode: 1,
          error: lastParseError
            ? `receipt at ${receiptPath} is unreadable JSON (${errorMessage(lastParseError)})`
            : `neither receipt nor running marker exists for ${specHash} under ${resolvedCwd}`,
          receiptPath,
        };
      }
    }

    if (timeoutMs !== null && elapsedMs >= timeoutMs) {
      const recheck = await tryReadReceipt(receiptPath, specHash);
      if (recheck.found) {
        await unlink(markerPath).catch(() => {});
        return {
          status: "completed",
          exitCode: 0,
          summary: recheck.summary,
          receiptPath,
        };
      }
      return {
        status: "timed_out",
        exitCode: 124,
        error: `timed out after ${Math.round(timeoutMs / 1000)}s waiting for receipt ${specHash}`,
        receiptPath,
      };
    }

    const remainingTimeout = timeoutMs === null ? pollMs : Math.max(10, timeoutMs - elapsedMs);
    await sleep(Math.min(pollMs, remainingTimeout), signal);
  }
}

function parseCliArgs(argv) {
  let specHash;
  let cwd;
  let timeoutSec = null;
  let pollMs = DEFAULT_POLL_MS;
  let staleMs = MARKER_STALE_MS;
  let startGraceMs = DEFAULT_START_GRACE_MS;

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (!["--spec-hash", "--cwd", "--timeout-sec", "--poll-ms", "--stale-ms", "--start-grace-ms"].includes(arg)) {
      return { error: `unknown argument: ${arg}` };
    }
    const val = argv[i + 1];
    if (!val || val.startsWith("--")) {
      return { error: `missing value for ${arg}` };
    }
    i += 1;
    switch (arg) {
      case "--spec-hash":
        specHash = val;
        break;
      case "--cwd":
        cwd = val;
        break;
      case "--timeout-sec":
        timeoutSec = Number(val);
        break;
      case "--poll-ms":
        pollMs = Number(val);
        break;
      case "--stale-ms":
        staleMs = Number(val);
        break;
      case "--start-grace-ms":
        startGraceMs = Number(val);
        break;
    }
  }

  try {
    requireString(specHash, "--spec-hash", { nonEmpty: true });
    if (!SAFE_SPEC_HASH_RE.test(specHash)) {
      throw new Error("--spec-hash must match 8–12 or 64 hexadecimal digits");
    }
    if (timeoutSec !== null) requirePositiveNumber(timeoutSec, "--timeout-sec");
    requirePositiveNumber(pollMs, "--poll-ms");
    requirePositiveNumber(staleMs, "--stale-ms");
    if (!Number.isFinite(startGraceMs) || startGraceMs < 0) {
      throw new Error("--start-grace-ms must be a non-negative number");
    }
  } catch (error) {
    return { error: errorMessage(error) };
  }

  return {
    specHash,
    cwd: cwd ?? process.cwd(),
    timeoutMs: timeoutSec === null ? null : timeoutSec * 1_000,
    pollMs,
    staleMs,
    startGraceMs,
    error: null,
  };
}

function isMainModule() {
  if (!process.argv[1]) return false;
  try {
    return realpathSync(fileURLToPath(import.meta.url)) === realpathSync(path.resolve(process.argv[1]));
  } catch {
    return false;
  }
}

async function main() {
  const parsed = parseCliArgs(process.argv.slice(2));
  if (parsed.error) {
    process.stderr.write(`[wait-receipt] ${parsed.error}\n`);
    return 1;
  }

  try {
    const result = await waitForReceipt({
      specHash: parsed.specHash,
      cwd: parsed.cwd,
      timeoutMs: parsed.timeoutMs,
      pollMs: parsed.pollMs,
      staleMs: parsed.staleMs,
      startGraceMs: parsed.startGraceMs,
      onHeartbeat({ elapsedSec, phase, events }) {
        process.stderr.write(`[wait-receipt] running ${elapsedSec}s; phase=${phase}; events=${events}\n`);
      },
    });

    if (result.status === "completed") {
      process.stdout.write(`${JSON.stringify(result.summary, null, 2)}\n`);
      return 0;
    }
    process.stderr.write(`[wait-receipt] ${result.error}\n`);
    return result.exitCode;
  } catch (error) {
    process.stderr.write(`[wait-receipt] ${errorMessage(error)}\n`);
    return 1;
  }
}

if (isMainModule()) {
  process.exitCode = await main();
}
