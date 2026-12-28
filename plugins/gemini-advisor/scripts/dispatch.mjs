#!/usr/bin/env node

import { spawn } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { existsSync } from "node:fs";
import { access, mkdir, open, readFile, realpath, stat, unlink } from "node:fs/promises";
import path from "node:path";
import { performance } from "node:perf_hooks";
import { fileURLToPath } from "node:url";
import {
  MARKER_STALE_MS,
  MAX_BRIEF_CHARS,
  SAFE_SPEC_HASH_RE,
  STATE_DIR_NAME,
  collectReviewDiff,
  countCompletedReviewRounds,
  MIGRATION_HINT,
  guardLane,
  isMainModule,
  normalizeFields,
  readSceneTemplate,
  reportVerificationMessage,
  expandScopedFiles,
  errorMessage,
  formatLogNote,
  hashSpec,
  parseReviewFindings,
  readLogTail,
  requireString,
  truncateMarkdown,
  unlinkQuietly,
  writeExclusive,
} from "./runner-common.mjs";
import { GPT_SERIES } from "./codex-models.mjs";
import { resolveDial, resolveAndCheckImages } from "./run-codex.mjs";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
export const PLUGIN_ROOT = path.resolve(SCRIPT_DIR, "..");
export const RUN_CODEX_PATH = path.join(SCRIPT_DIR, "run-codex.mjs");
export const WAIT_RECEIPT_PATH = path.join(SCRIPT_DIR, "wait-receipt.mjs");
const ASYNC_STARTUP_WAIT_MS = 3_000;
const ASYNC_POLL_INTERVAL_MS = 50;
const INPUT_KEYS = new Set([
  "scene", "cwd", "objective", "objective_file", "files", "interfaces", "constraints", "verification", "images",
  "resume_session_id", "model", "effort", "title", "timeout_sec", "idle_timeout_sec", "service_tier", "profile",
  "diff_ref", "no_diff", "async", "force", "startup_wait_ms", "deadline_ms",
]);

const runtime = {
  runner: "dispatch",
  diagnostic(message) {
    process.stderr.write(`[dispatch] ${message}\n`);
  },
};

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function fileExists(filePath) {
  try {
    await access(filePath);
    return true;
  } catch {
    return false;
  }
}

function splitCsvItems(value) {
  return value.split(",").map((item) => item.trim());
}

export function buildAwaitCommand(specHash, cwd) {
  if (typeof specHash !== "string" || !SAFE_SPEC_HASH_RE.test(specHash)) {
    throw new Error("invalid spec_hash");
  }
  return `node "${WAIT_RECEIPT_PATH}" --spec-hash ${specHash.slice(0, 12)} --cwd "${cwd}"`;
}

export function summarizeVerification(verification, receipt = {}) {
  const list = Array.isArray(verification) ? verification : [];
  const passed = list.filter((item) => item?.exit_code === 0).length;
  const failed = list.length - passed;
  let status, message;
  if (list.length) {
    status = failed ? "failed" : "passed";
    message = `${passed}/${list.length} verification commands passed.`;
  } else if (receipt.mode === "report" || ["plan", "review"].includes(receipt.scene)) {
    status = "not_run_report";
    message = reportVerificationMessage(receipt.ignored_verification_count);
  } else if (receipt.error_class && !["complete", "no_diff"].includes(receipt.error_class)) {
    status = "not_run_aborted";
    message = "Run stopped before verification.";
  } else {
    status = "none_unverified";
    message = "No verification commands supplied. The runner did not verify the work.";
  }
  return {
    status,
    message,
    total: list.length,
    passed,
    failed,
    all_passed: list.length > 0 ? failed === 0 : null,
    results: list.map((item) => ({
      command: item?.command ?? "",
      exit_code: item?.exit_code ?? null,
      output_log: item?.output_log ?? null,
    })),
  };
}

// Returns the lines of the GAPS section and the others. The section ends only at a heading written like its own,
// so an unusual layout puts too much under GAPS instead of losing a gap.
function splitGaps(text) {
  const heading = /^(?:WORKER REPORT\W+)?([\s>#*_`\d.)|-]*)(GAPS|OBJECTIVE|CHANGES|VERIFIED)(?=[\s*_`]*(?:$|[:：(（–—|]|-\s|none\b)|[*_`])/i;
  const gaps = [];
  const rest = [];
  let open = null;
  for (const line of text.split(/\r?\n/)) {
    const [, prefix, label] = heading.exec(line) ?? [];
    if (label) {
      const style = `${prefix.replace(/\d+/g, "1")}${label === label.toUpperCase()}`;
      if (label.toUpperCase() === "GAPS") open ??= style;
      else if (open === style) open = null;
    }
    (open === null ? rest : gaps).push(line);
  }
  return { gaps: gaps.join("\n").trim(), rest: rest.join("\n").trim() };
}

// GAPS stays whole, even past MAX_BRIEF_CHARS; only the rest is cut.
function excerptWorkReport(message) {
  const text = (typeof message === "string" ? message : "").trim();
  if (!text) return { text: "", truncated: false, note: "The run returned no report, so whether it has gaps is unknown." };
  const { gaps, rest } = splitGaps(text);
  const note = gaps ? null : "The report has no GAPS section, so whether it has gaps is unknown.";
  if (!gaps || text.length <= MAX_BRIEF_CHARS) return { ...truncateMarkdown(text, MAX_BRIEF_CHARS), note };
  if (!rest) return { text: gaps, truncated: false, note };
  const cut = truncateMarkdown(rest, MAX_BRIEF_CHARS - gaps.length - 2);
  return { text: cut.text ? `${gaps}\n\n${cut.text}` : gaps, truncated: cut.truncated, note };
}

export function formatReceiptSummary(receipt, receiptPath, specHashOverride = null) {
  const reportText = typeof receipt?.report === "string" ? receipt.report : "";
  const excerpt = receipt?.scene === "work"
    ? excerptWorkReport(receipt.codex_final_message)
    : (() => {
      const cut = truncateMarkdown(reportText, MAX_BRIEF_CHARS);
      return {
        ...cut,
        note: receipt?.scene === "review" && cut.truncated
          ? "The review report was truncated; read receipt_path for all findings (including Rare items)."
          : null,
      };
    })();
  const findings = receipt?.scene === "review"
    ? parseReviewFindings(reportText)
    : { verdict: null, blocking_count: null, suggestion_count: null };
  const pendingPath = receipt?.error_class !== "complete"
    && typeof receipt?.pending_path === "string"
    && receipt.pending_path
    && existsSync(receipt.pending_path)
    ? receipt.pending_path
    : null;

  return {
    ok: receipt?.error_class === "complete",
    spec_hash: receipt?.spec_hash ?? specHashOverride,
    run_status: receipt?.error_class ?? null,
    error_class: receipt?.error_class ?? null,
    reason: receipt?.reason ?? null,
    codex_session_id: receipt?.codex_session_id ?? null,
    lane_finished_at: receipt?.lane_finished_at ?? null,
    model_used: receipt?.model_used ?? receipt?.model ?? null,
    effort: receipt?.effort ?? null,
    scene: receipt?.scene ?? null,
    after: typeof receipt?.after === "string" && receipt.after ? receipt.after : null,
    verdict: receipt?.scene === "review" ? receipt.verdict ?? findings.verdict : null,
    blocking_count: receipt?.blocking_count ?? findings.blocking_count,
    suggestion_count: receipt?.suggestion_count ?? findings.suggestion_count,
    changed_files: Array.isArray(receipt?.changed_files) ? receipt.changed_files : [],
    verification_summary: summarizeVerification(receipt?.verification, receipt),
    report_note: excerpt.note,
    report_excerpt: excerpt.text,
    truncated: excerpt.truncated,
    pending_path: pendingPath,
    receipt_path: receiptPath,
    next_action: receipt?.next_action ?? null,
  };
}

function makeSlug(scene, title, objective) {
  const base = (title || objective || scene)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 32) || "task";
  const suffix = randomBytes(4).toString("hex");
  return `${Date.now()}-${scene}-${base}-${suffix}`;
}

function buildPendingSpec(input, sceneTemplate, diffAttachment, effectiveMode) {
  const sections = [sceneTemplate, `## Task Objective\n${input.objective.trim()}`];
  if (diffAttachment.note) sections.push(diffAttachment.note);
  if (diffAttachment.inlineText) {
    sections.push(
      `## Collected Git Diff (base: ${diffAttachment.baseRef})\n\`\`\`diff\n${diffAttachment.inlineText}\n\`\`\``,
    );
  } else if (diffAttachment.tempDiffPath) {
    sections.push(
      `## Collected Git Diff (base: ${diffAttachment.baseRef})\nDiff exceeds 60 KB (${diffAttachment.byteLength} bytes). Read full diff at: ${diffAttachment.tempDiffPath}`,
    );
  }

  const spec = {
    dispatch_id: randomUUID(),
    scene: input.scene,
    mode: effectiveMode,
    objective: sections.join("\n\n"),
    files: input.files,
    interfaces: input.interfaces,
    constraints: input.constraints,
    verification: input.verification,
    ignored_verification_count: input.ignored_verification_count,
    no_diff: Boolean(input.no_diff),
  };

  if (input.model !== undefined) spec.model = input.model;
  if (input.effort !== undefined) spec.effort = input.effort;
  if (input.images.length > 0) spec.images = input.images;
  if (input.service_tier !== undefined) spec.service_tier = input.service_tier;
  if (input.profile !== undefined) spec.profile = input.profile;
  if (input.timeout_sec !== undefined) spec.timeout_sec = input.timeout_sec;
  if (input.idle_timeout_sec !== undefined) spec.idle_timeout_sec = input.idle_timeout_sec;
  if (input.resume_session_id !== undefined) spec.resume_session_id = input.resume_session_id;
  if (input.title) spec.title = input.title;

  return spec;
}

async function isInsidePluginRoot(dirPath) {
  let normRoot = await realpath(PLUGIN_ROOT).catch(() => path.resolve(PLUGIN_ROOT));
  let normTarget = await realpath(dirPath).catch(() => path.resolve(dirPath));
  if (process.platform === "win32") {
    normRoot = normRoot.toLowerCase();
    normTarget = normTarget.toLowerCase();
  }
  const rel = path.relative(normRoot, normTarget);
  return rel === "" || (rel !== ".." && !rel.startsWith(`..${path.sep}`) && !path.isAbsolute(rel));
}

export async function prepareDispatch(rawInput) {
  guardLane();
  const unknown = Object.keys(rawInput).filter((key) => !INPUT_KEYS.has(key));
  if (unknown.length) throw new Error(`Unknown keys: ${unknown.join(", ")}. ${MIGRATION_HINT}`);
  if (rawInput.cwd !== undefined) requireString(rawInput.cwd, "cwd", { nonEmpty: true });
  const cwd = path.resolve(rawInput.cwd ?? process.cwd());
  if (!(await stat(cwd)).isDirectory()) throw new Error("cwd must be a directory");
  if (await isInsidePluginRoot(cwd)) {
    throw new Error(`cwd cannot be inside the plugin directory (${PLUGIN_ROOT}); pass the target workspace path`);
  }
  const { scene } = rawInput;
  const template = await readSceneTemplate(scene);
  const warnings = [];
  if (rawInput.diff_ref !== undefined) {
    requireString(rawInput.diff_ref, "diff_ref");
    if (rawInput.no_diff) throw new Error("--no-diff and --diff are mutually exclusive");
  }

  let objective = rawInput.objective;
  if (rawInput.objective_file !== undefined) {
    requireString(rawInput.objective_file, "objective_file", { nonEmpty: true });
    if (objective !== undefined) {
      throw new Error("objective and objective_file are mutually exclusive");
    }
    const objPath = path.isAbsolute(rawInput.objective_file)
      ? rawInput.objective_file
      : path.resolve(cwd, rawInput.objective_file);
    objective = await readFile(objPath, "utf8");
  }
  requireString(objective, "objective", { nonEmpty: true });

  const input = normalizeFields({ ...rawInput, objective }, template.mode, warnings);
  const dial = await resolveDial(input, template, cwd, warnings);
  if (input.resume_session_id !== undefined) {
    input.model = dial.model;
    input.effort = dial.effort ?? undefined;
  }
  await resolveAndCheckImages(input.images, cwd);
  if (scene === "review" && rawInput.resume_session_id !== undefined) {
    const rounds = await countCompletedReviewRounds(cwd, rawInput.resume_session_id);
    const prefix = `=== Round ${rounds + 1} ===`;
    input.objective = `${prefix}\n${objective.replace(/^\s*=== Round \d+ ===\s*/u, "")}`;
  }
  let diffAttachment = {};
  if (template.auto_diff && !input.no_diff && (input.diff_ref !== undefined || !/diff --git/m.test(objective))) {
    const diff = await collectReviewDiff(runtime, cwd, input.diff_ref?.trim(), input.files);
    if (!diff) {
      const note = "Outside a Git work tree. Supply --files or files to include file contents for review.";
      warnings.push(note);
      diffAttachment = { note };
    } else {
      diffAttachment = diff.byteLength ? diff : { note: `No Git changes relative to ${diff.baseRef}.` };
    }
  } else {
    await expandScopedFiles(cwd, input.files);
  }

  try {
    const spec = buildPendingSpec(input, template.body, diffAttachment, template.mode);
    const pendingDir = path.join(cwd, STATE_DIR_NAME, "pending");
    await mkdir(pendingDir, { recursive: true });
    const slug = makeSlug(scene, input.title, objective);
    const pendingPath = path.join(pendingDir, `${slug}.json`);
    const specText = `${JSON.stringify(spec, null, 2)}\n`;
    const specHash = hashSpec(Buffer.from(specText, "utf8"));
    const runningMarker = path.join(cwd, STATE_DIR_NAME, "running", `${specHash}.json`);
    const runningLog = path.join(cwd, STATE_DIR_NAME, "running", `${specHash}.log`);
    const receiptPath = path.join(cwd, STATE_DIR_NAME, "receipts", `${specHash}.json`);

    try {
      const markerInfo = await stat(runningMarker);
      if (Date.now() - markerInfo.mtimeMs < MARKER_STALE_MS) {
        throw new Error(`another runner is already active for spec_hash ${specHash}`);
      }
    } catch (error) {
      if (error?.code !== "ENOENT") {
        throw error;
      }
    }
    await writeExclusive(pendingPath, specText);

    return {
      cwd,
      specHash,
      pendingPath,
      runningMarker,
      runningLog,
      receiptPath,
      warnings,
      after: template.after,
      awaitCommand: buildAwaitCommand(specHash, cwd),
      tempDiffPath: diffAttachment.tempDiffPath,
      force: Boolean(rawInput.force),
    };
  } catch (error) {
    if (diffAttachment.tempDiffPath) {
      await unlink(diffAttachment.tempDiffPath).catch(() => {});
    }
    throw error;
  }
}

function buildRunCodexArgs(prepared) {
  const args = [RUN_CODEX_PATH, "--spec", prepared.pendingPath, "--cwd", prepared.cwd];
  if (prepared.force) args.push("--force");
  if (prepared.tempDiffPath) args.push("--cleanup-file", prepared.tempDiffPath);
  return args;
}

async function cleanupFailedLaunch(prepared) {
  try {
    if (hashSpec(await readFile(prepared.pendingPath)) === prepared.specHash) await unlink(prepared.pendingPath);
  } catch (error) {
    if (error.code !== "ENOENT") runtime.diagnostic(`Could not clear pending spec: ${errorMessage(error)}`);
  }
}

export async function launchAsyncRun(rawInput) {
  const prepared = await prepareDispatch(rawInput);
  const startupWaitMs =
    typeof rawInput.startup_wait_ms === "number" && Number.isFinite(rawInput.startup_wait_ms) && rawInput.startup_wait_ms > 0
      ? Math.min(rawInput.startup_wait_ms, ASYNC_STARTUP_WAIT_MS)
      : ASYNC_STARTUP_WAIT_MS;

  let keepLog = false;
  try {
    const args = buildRunCodexArgs(prepared);
    await mkdir(path.dirname(prepared.runningLog), { recursive: true });
    const logHandle = await open(prepared.runningLog, "w", 0o600);
    let spawnError = null;
    let earlyExitCode = null;
    try {
      const child = spawn(process.execPath, args, {
        cwd: prepared.cwd,
        detached: true,
        stdio: ["ignore", "ignore", logHandle.fd],
        windowsHide: true,
      });
      child.once("error", (error) => {
        spawnError = error;
      });
      child.once("exit", (code) => {
        earlyExitCode = code ?? 1;
      });
      child.unref();
    } finally {
      await logHandle.close();
    }

    const deadline =
      typeof rawInput.deadline_ms === "number" && Number.isFinite(rawInput.deadline_ms)
        ? Math.min(performance.now() + startupWaitMs, rawInput.deadline_ms)
        : performance.now() + startupWaitMs;
    while (performance.now() < deadline) {
      if (spawnError) {
        throw new Error(`failed to spawn run-codex.mjs: ${errorMessage(spawnError)}`);
      }
      if ((await fileExists(prepared.runningMarker)) || (await fileExists(prepared.receiptPath))) {
        break;
      }
      if (earlyExitCode !== null) {
        break;
      }
      await sleep(ASYNC_POLL_INTERVAL_MS);
    }

    if (spawnError) {
      throw new Error(`failed to spawn run-codex.mjs: ${errorMessage(spawnError)}`);
    }

    const receiptReady = await fileExists(prepared.receiptPath);
    const markerReady = await fileExists(prepared.runningMarker);
    if (!receiptReady && !markerReady && earlyExitCode !== null) {
      keepLog = true;
      const logInfo = await readLogTail(prepared.runningLog);
      throw new Error(`run-codex.mjs exited early with code ${earlyExitCode} without receipt or running marker${formatLogNote(logInfo)}`);
    }
    if (receiptReady) {
      try {
        const receipt = JSON.parse(await readFile(prepared.receiptPath, "utf8"));
        if (receipt?.error_class === "complete") await unlinkQuietly(prepared.runningLog, 5, 50, runtime.diagnostic);
      } catch (error) {
        runtime.diagnostic(`Could not read receipt for log cleanup: ${errorMessage(error)}`);
      }
    }

    return {
      ok: true,
      mode: "async",
      warnings: prepared.warnings,
      status: receiptReady ? "completed" : "running",
      spec_hash: prepared.specHash,
      pending_path: prepared.pendingPath,
      running_marker: prepared.runningMarker,
      running_log: prepared.runningLog,
      receipt_path: prepared.receiptPath,
      await_command: prepared.awaitCommand,
    };
  } catch (error) {
    if (prepared.tempDiffPath) await unlink(prepared.tempDiffPath).catch(() => {});
    await cleanupFailedLaunch(prepared);
    if (!keepLog) await unlinkQuietly(prepared.runningLog, 5, 50, runtime.diagnostic);
    throw error;
  }
}

async function runSyncDispatch(rawInput) {
  const prepared = await prepareDispatch(rawInput);
  prepared.warnings.forEach(runtime.diagnostic);
  const args = buildRunCodexArgs(prepared);

  try {
    const { code, stdout } = await new Promise((resolve, reject) => {
      const child = spawn(process.execPath, args, {
        cwd: prepared.cwd,
        stdio: ["ignore", "pipe", "pipe"],
        windowsHide: true,
      });
      const outChunks = [];
      child.stdout.on("data", (chunk) => outChunks.push(chunk));
      child.stderr.on("data", (chunk) => process.stderr.write(chunk));
      child.once("error", reject);
      child.once("exit", (exitCode) => {
        resolve({
          code: exitCode ?? 1,
          stdout: Buffer.concat(outChunks).toString("utf8"),
        });
      });
    });

    let receipt;
    try {
      receipt = JSON.parse(await readFile(prepared.receiptPath, "utf8"));
    } catch {
      if (!stdout.trim()) {
        throw new Error(`run-codex.mjs exited with code ${code} without producing a receipt`);
      }
      receipt = JSON.parse(stdout);
    }

    const summary = formatReceiptSummary(receipt, prepared.receiptPath, prepared.specHash);
    const result = { mode: "sync", ...summary };
    process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
    process.stderr.write(`run: ${summary.run_status}${summary.reason ? ` (${summary.reason})` : ""}\n`);
    process.stderr.write(`verification: ${summary.verification_summary.status} — ${summary.verification_summary.message}\n`);
    if (receipt.mode === "report") process.stderr.write(`verdict: ${summary.verdict ?? "n/a"}\n`);
    if (summary.report_note) process.stderr.write(`report: ${summary.report_note}\n`);
    const afterText = summary.after ?? prepared.after;
    const next = summary.ok ? [afterText, summary.next_action] : [summary.next_action ?? afterText];
    process.stderr.write(`[Next] ${next.filter(Boolean).join(" ")}\n`);
    return code === 0 && receipt?.error_class === "complete" ? 0 : 1;
  } catch (error) {
    if (!(await fileExists(prepared.receiptPath))) await cleanupFailedLaunch(prepared);
    throw error;
  } finally {
    if (prepared.tempDiffPath) {
      await unlink(prepared.tempDiffPath).catch(() => {});
    }
  }
}

function parseCliArgs(argv) {
  const input = {
    files: [],
    verification: [],
    images: [],
    async: false,
    force: false,
    no_diff: false,
  };
  let error = null;

  const seen = new Set();
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    const key = arg === "--resume" ? "resume_session_id" : arg === "--diff" ? "diff_ref" : arg.slice(2).replaceAll("-", "_");
    const repeat = ["files", "images", "verification"].includes(key);
    if (!arg.startsWith("--") || arg.includes("_") || !INPUT_KEYS.has(key)
      || ["--resume-session-id", "--diff-ref", "--startup-wait-ms", "--deadline-ms"].includes(arg)) {
      error = `unknown argument: ${arg}. ${MIGRATION_HINT}`;
      break;
    }
    if (seen.has(key) && !repeat) {
      error = `${arg} may only be provided once`;
      break;
    }
    seen.add(key);
    if (["async", "force", "no_diff"].includes(key)) {
      input[key] = true;
      continue;
    }
    const val = argv[i + 1];
    if (key === "diff_ref" && (!val || val.startsWith("--"))) {
      input.diff_ref = "";
      continue;
    }
    if (val === undefined || (val.startsWith("--") && !["objective", "interfaces", "constraints", "verification", "title"].includes(key))) {
      error = `missing value for ${arg}`;
      break;
    }
    i += 1;
    if (key === "verification") input.verification.push(val);
    else if (repeat) input[key].push(...splitCsvItems(val));
    else input[key] = key.endsWith("_sec") ? Number(val) : val;
  }

  return { input, error };
}

async function main() {
  if (process.argv.length === 3 && process.argv[2] === "--help") {
    process.stdout.write(`Usage: dispatch.mjs --scene <plan|work|review> (--objective <text> | --objective-file <file>)
  [--cwd <dir>] [--files <paths>] [--interfaces <text>] [--constraints <text>] [--images <paths>]
  [--verification <command>] [--resume <id>] [--model <series|id>] [--effort <level>] [--title <text>]
  [--service-tier <tier>] [--profile <name>] [--timeout-sec <n>] [--idle-timeout-sec <n>]
  [--diff [ref] | --no-diff] [--async] [--force]
Only work runs verification commands (plan/review ignore them; put existing results in --constraints).
Omit --model/--effort for scene default on a new run (GPT series: ${GPT_SERIES.join(", ")}), or to keep prior values when resuming (on a new run only, setting --model without --effort uses that model's default effort).
--no-diff skips review auto-diff only. Repeat --files, --images or --verification as needed.
Use --force to override the 300s failure cooldown only.
--async returns await_command; run it in background and wait (never poll or kill active runners during normal waits).
On Windows CLI, omit --async and run sync in background.
`);
    return 0;
  }
  const { input, error } = parseCliArgs(process.argv.slice(2));
  if (error) {
    runtime.diagnostic(error);
    process.stdout.write(`${JSON.stringify({ ok: false, error }, null, 2)}\n`);
    return 1;
  }

  try {
    if (input.async) {
      const payload = await launchAsyncRun(input);
      payload.warnings.forEach(runtime.diagnostic);
      process.stdout.write(`${JSON.stringify(payload, null, 2)}\n`);
      return 0;
    }
    return await runSyncDispatch(input);
  } catch (err) {
    const msg = errorMessage(err);
    runtime.diagnostic(msg);
    process.stdout.write(`${JSON.stringify({ ok: false, error: msg }, null, 2)}\n`);
    return 1;
  }
}

if (isMainModule(import.meta.url)) {
  process.exitCode = await main();
}
