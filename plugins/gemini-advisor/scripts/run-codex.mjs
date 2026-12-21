#!/usr/bin/env node

import { spawn } from "node:child_process";
import { lstat, mkdir, readFile, realpath, stat, unlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { performance } from "node:perf_hooks";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import {
  HEARTBEAT_MS,
  INTERRUPT_GRACE_MS,
  PROCESS_GRACE_MS,
  STATE_DIR_NAME,
  TEMP_DIFF_NAME_RE,
  acquireRunningMarker,
  captureProcess,
  compareFileDigests,
  createDeadlineTimer,
  deriveTitle,
  digestFiles,
  errorMessage,
  hashSpec,
  killProcessTree,
  latestLaneActivity,
  monitorProcess,
  parseReviewFindings,
  readCooldown,
  recordCooldown,
  requirePositiveNumber,
  requireString,
  requireStringArray,
  runVerification,
  validateTitle,
} from "./runner-common.mjs";
import { SCENES, loadRoutingProfile, validateSceneSpec } from "./routing-profile.mjs";

const DEFAULT_IDLE_TIMEOUT_SEC = 600;
const interruption = new AbortController();
const SESSION_TIMEOUT_MS = 30_000;
const IS_WINDOWS = process.platform === "win32";
const VALID_SERVICE_TIERS = new Set(["fast"]);
const PREAMBLE_DIR = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
  "skills",
  "orchestration",
);
const PREAMBLE_PATH = path.join(PREAMBLE_DIR, "lane-preamble.md");
const REPORT_PREAMBLE_PATH = path.join(PREAMBLE_DIR, "lane-preamble-report.md");
const ROUTING_PROFILE_PATH = path.join(PREAMBLE_DIR, "routing-profile.md");
const SPEC_KEYS = new Set([
  "dispatch_id", "plan_id", "unit_names", "no_diff",
  "review_files", "review_sha256", "review_frozen_at",
  "scene",
  "mode",
  "objective",
  "files",
  "interfaces",
  "constraints",
  "verification",
  "model",
  "effort",
  "escalate_reason",
  "allow_stale_reuse_reason",
  "images",
  "service_tier",
  "profile",
  "timeout_sec",
  "idle_timeout_sec",
  "resume_session_id",
  "title",
]);

const progress = { phase: "preparing", events: 0, lastEventAt: null, sessionId: null };
let releaseRunningMarker = async () => {};
let refreshRunningMarker = () => {};
const runtime = {
  runner: "codex",
  heartbeatMs: HEARTBEAT_MS,
  forcedCleanup: false,
  onMarkerReady(fn) {
    refreshRunningMarker = fn;
  },
  diagnostic(message) {
    process.stderr.write(`[run-codex] ${message}\n`);
  },
};

function parseArguments(argv) {
  let specPath;
  let cwd;
  let force = false;
  const cleanupFiles = [];

  for (let index = 0; index < argv.length; index += 1) {
    const argument = argv[index];
    if (argument === "--force") {
      if (force) return { specPath, cwd, force, cleanupFiles, error: "--force may only be provided once" };
      force = true;
      continue;
    }
    if (!["--spec", "--cwd", "--cleanup-file"].includes(argument)) {
      return { specPath, cwd, force, cleanupFiles, error: `unknown argument: ${argument}` };
    }

    const value = argv[index + 1];
    if (!value || value.startsWith("--")) {
      return { specPath, cwd, force, cleanupFiles, error: `missing value for ${argument}` };
    }
    if (argument === "--spec") {
      if (specPath !== undefined) return { specPath, cwd, force, cleanupFiles, error: "--spec may only be provided once" };
      specPath = value;
    } else if (argument === "--cwd") {
      if (cwd !== undefined) return { specPath, cwd, force, cleanupFiles, error: "--cwd may only be provided once" };
      cwd = value;
    } else if (argument === "--cleanup-file") {
      cleanupFiles.push(value);
    }
    index += 1;
  }

  if (specPath === undefined) {
    return { specPath, cwd, force, cleanupFiles, error: "--spec is required" };
  }
  return { specPath, cwd, force, cleanupFiles, error: null };
}

function normalizeSpec(value) {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("spec must be a JSON object");
  }

  const unknownKeys = Object.keys(value).filter((key) => !SPEC_KEYS.has(key));
  if (unknownKeys.length > 0) {
    throw new Error(`unknown top-level key(s): ${unknownKeys.join(", ")}`);
  }

  requireString(value.scene, "scene", { nonEmpty: true });
  if (!SCENES.includes(value.scene)) {
    throw new Error(`scene must be one of: ${SCENES.join(", ")}`);
  }
  const expectedMode = value.scene === "work" ? "implement" : "report";
  if (value.mode !== undefined) {
    requireString(value.mode, "mode");
    if (!["implement", "report"].includes(value.mode)) {
      throw new Error("mode must be one of: implement, report");
    }
    if (value.mode !== expectedMode) {
      throw new Error(`scene ${value.scene} requires mode ${expectedMode}`);
    }
  }
  const mode = expectedMode;

  requireString(value.objective, "objective", { nonEmpty: true });
  requireStringArray(value.files, "files", { nonEmptyItems: true });
  if (value.dispatch_id !== undefined) requireString(value.dispatch_id, "dispatch_id", { nonEmpty: true });
  if (value.plan_id != null) requireString(value.plan_id, "plan_id", { nonEmpty: true });
  if (value.unit_names != null) requireStringArray(value.unit_names, "unit_names", { nonEmptyItems: true });
  if (value.review_files != null) requireStringArray(value.review_files, "review_files", { nonEmptyItems: true });
  if (value.no_diff !== undefined && typeof value.no_diff !== "boolean") throw new Error("no_diff must be boolean");
  requireString(value.interfaces, "interfaces");
  requireString(value.constraints, "constraints");
  requireStringArray(value.verification, "verification", {
    nonEmptyItems: true,
    minLength: mode === "report" ? 0 : 1,
  });

  if (value.allow_stale_reuse_reason !== undefined) {
    requireString(value.allow_stale_reuse_reason, "allow_stale_reuse_reason", { nonEmpty: true });
  }
  if (value.images !== undefined) {
    requireStringArray(value.images, "images", { nonEmptyItems: true });
  }
  if (value.service_tier !== undefined) {
    requireString(value.service_tier, "service_tier");
    if (!VALID_SERVICE_TIERS.has(value.service_tier)) {
      throw new Error(`service_tier must be one of: ${[...VALID_SERVICE_TIERS].join(", ")}`);
    }
  }
  if (value.profile !== undefined) {
    requireString(value.profile, "profile", { nonEmpty: true });
  }
  if (value.timeout_sec !== undefined) {
    requirePositiveNumber(value.timeout_sec, "timeout_sec");
  }
  if (value.idle_timeout_sec !== undefined) {
    requirePositiveNumber(value.idle_timeout_sec, "idle_timeout_sec");
  }
  if (value.resume_session_id !== undefined) {
    requireString(value.resume_session_id, "resume_session_id", { nonEmpty: true });
  }
  if (value.title !== undefined) {
    validateTitle(value.title);
  }

  return {
    scene: value.scene,
    dispatch_id: value.dispatch_id,
    plan_id: value.plan_id,
    unit_names: value.unit_names,
    no_diff: Boolean(value.no_diff),
    review_files: value.review_files,
    review_sha256: value.review_sha256,
    review_frozen_at: value.review_frozen_at,
    mode,
    objective: value.objective,
    files: value.files,
    interfaces: value.interfaces,
    constraints: value.constraints,
    verification: value.verification,
    model: value.model,
    effort: value.effort,
    escalate_reason: value.escalate_reason,
    allow_stale_reuse_reason: value.allow_stale_reuse_reason ?? null,
    images: value.images ?? [],
    service_tier: value.service_tier ?? null,
    profile: value.profile ?? null,
    timeout_sec: value.timeout_sec ?? null,
    idle_timeout_sec: value.idle_timeout_sec ?? DEFAULT_IDLE_TIMEOUT_SEC,
    resume_session_id: value.resume_session_id ?? null,
    title: value.title ?? null,
  };
}

async function resolveAndCheckImages(images, cwd) {
  const resolved = [];
  for (const imagePath of images) {
    const absPath = path.isAbsolute(imagePath) ? imagePath : path.resolve(cwd, imagePath);
    let info;
    try {
      info = await stat(absPath);
    } catch (error) {
      throw new Error(`image path unreadable (${imagePath}): ${errorMessage(error)}`);
    }
    if (!info.isFile()) {
      throw new Error(`image path is not a regular file: ${imagePath}`);
    }
    resolved.push(absPath);
  }
  return resolved;
}

function renderPrompt(spec) {
  const files = spec.files.map((file) => `- ${file}`).join("\n");
  const sections = [
    "# Objective",
    spec.objective,
    "# Files",
    files,
    "# Interfaces",
    spec.interfaces,
    "# Constraints",
    spec.constraints,
  ];
  if (spec.verification.length > 0) {
    const verification = spec.verification.join("\n");
    sections.push(
      "# Verification",
      `\`\`\`bash\n${verification}\n\`\`\``,
      "The runner runs these commands itself after you exit and records their exit codes and output in the receipt; that run is the receipt's evidence, and a non-zero exit is your failure. Before you exit, run once each listed command you have not seen pass since your last relevant edit; fix a failure inside your scope, and report under GAPS a failure that a reserved operation or the environment blocks.",
    );
  }
  return sections.join("\n\n");
}

function isSessionId(value) {
  return typeof value === "string" && value.trim() !== "";
}

const SESSION_EXTRACTORS = [
  (event) => event.thread_id,
  (event) => event.session_id,
  (event) => event.rollout_id,
  (event) => event.session?.session_id,
  (event) => event.session?.thread_id,
  (event) => event.msg?.session_id,
  (event) => event.msg?.thread_id,
  (event) => event.msg?.session?.session_id,
  (event) => event.msg?.session?.thread_id,
  (event) => event.msg?.payload?.session_id,
  (event) => event.msg?.payload?.thread_id,
  (event) => event.payload?.session_id,
  (event) => event.payload?.thread_id,
  (event) => event.payload?.session?.session_id,
  (event) => event.payload?.session?.thread_id,
];

function extractSessionId(event) {
  for (const extract of SESSION_EXTRACTORS) {
    const candidate = extract(event);
    if (isSessionId(candidate)) {
      return candidate;
    }
  }
  return null;
}

// shell:true on Windows concatenates args without escaping, so quoting is manual.
function quoteForShell(argument) {
  return /[\s"^&|<>()%!]/u.test(argument) ? `"${argument.replace(/"/gu, '""')}"` : argument;
}

async function codexIsAvailable() {
  const result = await captureProcess(runtime, "codex", ["--version"], { shell: IS_WINDOWS });
  return result.error === null && result.code === 0;
}

function observeCodexEvents(child, state, onEvent) {
  const lines = createInterface({ input: child.stdout, crlfDelay: Infinity });
  lines.on("line", (line) => {
    let event;
    try {
      event = JSON.parse(line);
    } catch {
      return;
    }

    const observedAt = performance.now();
    state.maxIdleMs = Math.max(
      state.maxIdleMs ?? 0,
      Math.floor(observedAt - state.lastEventAt),
    );
    state.lastEventAt = observedAt;
    state.eventObserved = true;
    progress.events += 1;
    progress.lastEventAt = Date.now();
    onEvent();

    if (state.codexSessionId === null) {
      const sessionId = extractSessionId(event);
      if (sessionId !== null) {
        state.codexSessionId = sessionId;
        progress.sessionId = sessionId;
        refreshRunningMarker();
      }
    }
    if (event.type === "item.completed" && event.item?.type === "agent_message") {
      if (typeof event.item.text === "string") {
        state.codexFinalMessage = event.item.text;
      }
    }
    if (event.type === "turn.completed") {
      state.terminalEventAt = Date.now();
    }
  });
  return lines;
}

async function executeCodex(spec, cwd, promptContents) {
  const state = {
    codexSessionId: spec.resume_session_id,
    codexFinalMessage: null,
    laneFinishedAt: null,
    terminalEventAt: null,
    maxIdleMs: null,
    lastEventAt: null,
    eventObserved: false,
    resumed: spec.resume_session_id !== null,
  };
  const profileArgs = spec.profile === null ? [] : ["--profile", spec.profile];
  const imageArgs = spec.images.map((imagePath) => `--image=${imagePath}`);
  const args = spec.resume_session_id === null
    ? [
      "exec",
      ...profileArgs,
      "--json",
      "--model", spec.model,
      "-c", `model_reasoning_effort=${spec.effort}`,
      // workspace-write on Windows raises Win32 1312 (no logon session for the restricted token).
      "--sandbox", spec.mode === "report"
        ? "read-only"
        : IS_WINDOWS ? "danger-full-access" : "workspace-write",
      "--skip-git-repo-check",
      ...imageArgs,
      "--cd", cwd,
    ]
    : [
      "exec",
      ...profileArgs,
      ...(spec.mode === "report" ? ["--sandbox", "read-only"] : []),
      "resume",
      "--json",
      "--model", spec.model,
      "-c", `model_reasoning_effort=${spec.effort}`,
      "--skip-git-repo-check",
      ...imageArgs,
    ];
  if (spec.service_tier !== null) {
    args.push("-c", `service_tier=${spec.service_tier}`);
  }
  if (spec.resume_session_id !== null) {
    args.push(spec.resume_session_id, "-");
  }
  if (interruption.signal.aborted) {
    return { ...state, childPid: null, childExitCode: null, processStopped: true, errorClass: "interrupted", endToCloseMs: null };
  }
  state.lastEventAt = performance.now();
  const child = spawn("codex", IS_WINDOWS ? args.map(quoteForShell) : args, {
    cwd,
    detached: process.platform !== "win32",
    shell: IS_WINDOWS,
    stdio: ["pipe", "pipe", "pipe"],
    windowsHide: true,
  });

  let failure = null;
  let exited = false;
  let termination = Promise.resolve();
  let clearIdleTimer = () => {};
  let clearSessionTimer = () => {};
  const lifecycle = monitorProcess(runtime, child, (exitedAt = null) => {
    state.laneFinishedAt = exitedAt;
    exited = true;
    clearWallTimer();
    clearIdleTimer();
    clearSessionTimer();
  });
  const failAndKill = (errorClass) => {
    if (failure !== null || exited) return;
    failure = errorClass;
    lifecycle.stop(process.platform === "win32"
      ? PROCESS_GRACE_MS
      : INTERRUPT_GRACE_MS + PROCESS_GRACE_MS);
    termination = killProcessTree(runtime, child);
  };
  const armIdleTimer = () => {
    if (failure !== null || exited) return;
    clearIdleTimer();
    clearIdleTimer = createDeadlineTimer(
      spec.idle_timeout_sec * 1_000,
      () => {
        if (state.lastEventAt !== null) {
          state.maxIdleMs = Math.max(
            state.maxIdleMs ?? 0,
            Math.floor(performance.now() - state.lastEventAt),
          );
        }
        failAndKill("idle_timeout");
      },
    );
  };
  const onInterrupt = () => failAndKill("interrupted");
  interruption.signal.addEventListener("abort", onInterrupt, { once: true });
  const clearWallTimer = spec.timeout_sec === null
    ? () => {}
    : createDeadlineTimer(
      spec.timeout_sec * 1_000,
      () => failAndKill("timeout"),
    );
  if (state.resumed) {
    armIdleTimer();
  } else {
    clearSessionTimer = createDeadlineTimer(
      SESSION_TIMEOUT_MS,
      () => {
        if (!state.eventObserved) failAndKill("preparation_stalled");
      },
    );
  }

  const events = observeCodexEvents(child, state, () => {
    clearSessionTimer();
    armIdleTimer();
  });
  child.stderr.pipe(process.stderr);
  child.stdin.on("error", (error) => runtime.diagnostic(`codex stdin failed: ${errorMessage(error)}`));
  child.stdin.end(promptContents);

  const result = await lifecycle.done;
  events.close();
  child.stderr.unpipe(process.stderr);
  exited = true;
  interruption.signal.removeEventListener("abort", onInterrupt);
  clearWallTimer();
  clearIdleTimer();
  clearSessionTimer();
  const endToCloseMs = state.terminalEventAt === null || result.closedAt === null
    ? null
    : Math.max(0, result.closedAt - state.terminalEventAt);
  await termination;

  if (failure === null && (result.spawnError || result.code !== 0)) {
    failure = "codex_failed";
  } else if (failure === null && !state.eventObserved) {
    failure = "preparation_stalled";
  }

  return {
    ...state,
    childPid: child.pid ?? null,
    childExitCode: result.code,
    processStopped: result.stopped,
    errorClass: failure,
    endToCloseMs,
  };
}

function buildDiagnostics(state) {
  let reason = state.errorReason;
  let nextAction = state.errorNextAction;

  switch (state.errorClass) {
    case "complete":
      return { reason: null, next_action: null };
    case "spec_invalid":
      reason ??= "spec validation failed";
      nextAction ??= "Fix the invalid spec field(s) named in reason and re-run.";
      break;
    case "codex_unavailable":
      reason ??= "codex CLI is not available on PATH";
      nextAction ??= "Verify `codex` installation and authentication (or pass `--force` if cooling down), or inform the user.";
      break;
    case "preparation_stalled":
      reason ??= "no CLI events observed before startup deadline";
      nextAction ??= "Check codex CLI startup or network health, then retry once.";
      break;
    case "idle_timeout":
      reason ??= `no CLI events for ${state.idleTimeoutSec}s${
        state.maxIdleMs !== null ? ` (observed max_idle_ms=${state.maxIdleMs})` : ""
      }`;
      nextAction ??= "Resume with `resume_session_id` within 1 hour to let the lane finish, or raise `idle_timeout_sec`.";
      break;
    case "timeout":
      reason ??= `wall-clock timeout after ${state.timeoutSec}s`;
      nextAction ??= "Resume with `resume_session_id` within 1 hour to finish work and verification.";
      break;
    case "interrupted":
      reason ??= "run interrupted by signal";
      nextAction ??= "Resume with `resume_session_id` on an updated spec.";
      break;
    case "codex_failed":
      reason ??= `codex CLI exited with status ${state.childExitCode ?? "null"}`;
      nextAction ??= "Inspect stderr diagnostics and retry or escalate with `escalate_reason`.";
      break;
    case "verification_failed":
      reason ??= "one or more verification commands exited non-zero";
      nextAction ??= "Read `.gemini-advisor/receipts/<hash>.verification-*.log` and send a rework ticket with `resume_session_id` (or escalate on capability failure).";
      break;
    case "unexpected_diff":
      reason ??= `read-only report run dirtied ${state.changedFiles.length} file(s)`;
      nextAction ??= "Inspect and revert unexpected working-tree modifications before re-running the report.";
      break;
    case "empty_report":
      reason ??= "report-mode run produced an empty final message";
      nextAction ??= "Resume with `resume_session_id` or re-run asking explicitly for a structured report.";
      break;
    case "git_status_failed":
      reason ??= "could not read scoped files";
      nextAction ??= "Check scoped paths and read permissions before retrying.";
      break;
    case "no_diff":
      reason ??= "implement run changed no scoped files";
      nextAction ??= "Check the requested scope and report any non-reproducing defect before retrying.";
      break;
    default:
      reason ??= `run ended with ${state.errorClass}`;
      nextAction ??= "Inspect receipt details and retry.";
  }

  if (state.processStopped === false) {
    nextAction = `Exit of Codex CLI process (pid ${state.childPid ?? "unknown"}) was not observed; confirm and stop any surviving process before resuming or dispatching another writer. ${nextAction}`;
  }
  return { reason, next_action: nextAction };
}

function initialState(startedAt) {
  return {
    specHash: null,
    rawSpecObjective: null,
    scene: null,
    mode: null,
    escalated: false,
    escalateReason: null,
    allowStaleReuseReason: null,
    images: [],
    laneFinishedAt: null,
    cwd: process.cwd(),
    model: null,
    modelRequested: null,
    modelUsed: null,
    fallbackReason: null,
    effort: null,
    service_tier: null,
    profile: null,
    codexSessionId: null,
    resumedFrom: null,
    endToCloseMs: null,
    maxIdleMs: null,
    idleTimeoutSec: null,
    timeoutSec: null,
    childPid: null,
    childExitCode: null,
    processStopped: true,
    startedAt,
    errorClass: null,
    errorReason: null,
    errorNextAction: null,
    spec: null,
    specFiles: [],
    changedFiles: [],
    verification: [],
    codexFinalMessage: null,
  };
}

function buildReceipt(state) {
  const exitStatus = state.childExitCode ?? null;
  const reportText = state.mode === "report" ? (state.codexFinalMessage ?? "") : null;
  const findings = state.mode === "report" && state.scene === "review"
    ? parseReviewFindings(reportText)
    : { verdict: null, blocking_count: null, suggestion_count: null };
  const { reason, next_action } = buildDiagnostics(state);

  return {
    receipt_version: 1,
    scene: state.scene,
    mode: state.mode,
    escalated: state.escalated,
    escalate_reason: state.escalateReason,
    allow_stale_reuse_reason: state.allowStaleReuseReason,
    images: state.images,
    lane_finished_at: state.laneFinishedAt,
    report: reportText,
    verdict: findings.verdict,
    blocking_count: findings.blocking_count,
    suggestion_count: findings.suggestion_count,
    spec_hash: state.specHash,
    cwd: state.cwd,
    producer: "codex",
    model: state.model,
    model_requested: state.modelRequested,
    model_used: state.modelUsed,
    fallback_reason: state.fallbackReason,
    effort: state.effort,
    service_tier: state.service_tier,
    profile: state.profile,
    codex_session_id: state.codexSessionId,
    resumed_from: state.resumedFrom,
    end_to_close_ms: state.endToCloseMs,
    max_idle_ms: state.maxIdleMs,
    idle_timeout_sec: state.idleTimeoutSec,
    timeout_sec: state.timeoutSec,
    started_at: state.startedAt,
    finished_at: new Date().toISOString(),
    exit_status: exitStatus,
    error_class: state.errorClass,
    reason,
    next_action,
    dirty_baseline: null,
    spec_files: state.specFiles,
    changed_files: state.changedFiles,
    dispatch_id: state.spec?.dispatch_id ?? null,
    plan_id: state.spec?.plan_id ?? null,
    unit_names: state.spec?.unit_names ?? null,
    no_diff: Boolean(state.spec?.no_diff),
    review_files: state.scene === "review" ? state.spec?.review_files ?? null : null,
    review_sha256: state.scene === "review" ? state.spec?.review_sha256 ?? null : null,
    review_frozen_at: state.scene === "review" ? state.spec?.review_frozen_at ?? null : null,
    verification: state.verification,
    codex_final_message: state.codexFinalMessage,
  };
}

async function emitReceipt(state) {
  const receipt = buildReceipt(state);
  const json = `${JSON.stringify(receipt, null, 2)}\n`;

  if (state.specHash !== null) {
    const receiptDirectory = path.join(state.cwd, STATE_DIR_NAME, "receipts");
    const receiptPath = path.join(receiptDirectory, `${state.specHash}.json`);
    try {
      await mkdir(receiptDirectory, { recursive: true });
      await writeFile(receiptPath, json, "utf8");
    } catch (error) {
      runtime.diagnostic(`could not write receipt ${receiptPath}: ${errorMessage(error)}`);
      return 1;
    }
  }

  process.stdout.write(json);
  return receipt.error_class === "complete" ? 0 : 1;
}

async function loadSpec(specPath, state) {
  const raw = await readFile(specPath);
  state.specHash = hashSpec(raw);
  const value = JSON.parse(raw.toString("utf8"));
  state.scene = typeof value?.scene === "string" ? value.scene : null;
  state.mode = typeof value?.mode === "string" ? value.mode : null;
  if (Array.isArray(value?.files) && value.files.every((file) => typeof file === "string")) {
    state.specFiles = value.files;
  }
  state.rawSpecObjective = typeof value?.objective === "string" ? value.objective : null;
  return normalizeSpec(value);
}

async function cleanupValidatedTempDiffs(cleanupFiles, objectiveText) {
  if (!Array.isArray(cleanupFiles) || cleanupFiles.length === 0 || typeof objectiveText !== "string" || !objectiveText) return;
  let tmpRoot;
  try {
    tmpRoot = await realpath(tmpdir());
  } catch {
    return;
  }
  for (const cleanupPath of cleanupFiles) {
    if (typeof cleanupPath !== "string" || !cleanupPath) continue;
    try {
      const info = await lstat(cleanupPath);
      if (info.isSymbolicLink() || !info.isFile()) continue;
      const realTarget = await realpath(cleanupPath);
      if (path.dirname(realTarget) !== tmpRoot) continue;
      if (!TEMP_DIFF_NAME_RE.test(path.basename(realTarget))) continue;
      if (!objectiveText.includes(cleanupPath) && !objectiveText.includes(realTarget)) continue;
      await unlink(realTarget);
    } catch {
      // Ignore missing or unowned cleanup targets so receipt emission is never masked.
    }
  }
}

async function main() {
  const state = initialState(new Date().toISOString());
  const parsedArguments = parseArguments(process.argv.slice(2));
  return await runMainWithArgs(state, parsedArguments);
}

async function runMainWithArgs(state, parsedArguments) {
  if (parsedArguments.cwd !== undefined) {
    state.cwd = path.resolve(parsedArguments.cwd);
  }

  if (parsedArguments.error) {
    runtime.diagnostic(parsedArguments.error);
    state.errorClass = "spec_invalid";
    state.errorReason = parsedArguments.error;
    return emitReceipt(state);
  }

  let spec;
  let profile;
  try {
    try {
      spec = await loadSpec(parsedArguments.specPath, state);
      state.scene = spec.scene;
      state.spec = spec;
      state.mode = spec.mode;
      state.allowStaleReuseReason = spec.allow_stale_reuse_reason;
      state.service_tier = spec.service_tier;
      state.profile = spec.profile;
      state.codexSessionId = spec.resume_session_id;
      state.resumedFrom = spec.resume_session_id;
      state.idleTimeoutSec = spec.idle_timeout_sec;
      state.timeoutSec = spec.timeout_sec;

      profile = await loadRoutingProfile(ROUTING_PROFILE_PATH);
      const verdict = validateSceneSpec({
        scene: spec.scene,
        mode: spec.mode,
        model: spec.model,
        effort: spec.effort,
        escalateReason: spec.escalate_reason,
      }, profile);
      state.escalated = verdict.escalated;
      if (!verdict.valid) throw new Error(verdict.message);
      spec.model = verdict.effectiveModel;
      spec.effort = verdict.effectiveEffort;
      state.escalateReason = spec.escalate_reason ?? null;
      state.model = spec.model;
      state.modelRequested = spec.model;
      state.modelUsed = spec.model;
      state.effort = spec.effort;
    } catch (error) {
      const msg = errorMessage(error);
      runtime.diagnostic(`invalid spec: ${msg}`);
      state.errorClass = "spec_invalid";
      state.errorReason = msg;
      return emitReceipt(state);
    }

  try {
    spec.images = await resolveAndCheckImages(spec.images, state.cwd);
    state.images = spec.images;
  } catch (error) {
    const msg = errorMessage(error);
    runtime.diagnostic(`invalid spec: ${msg}`);
    state.errorClass = "spec_invalid";
    state.errorReason = msg;
    return emitReceipt(state);
  }

  if (spec.resume_session_id !== null) {
    try {
      const lastActivityMs = await latestLaneActivity(
        state.cwd,
        spec.resume_session_id,
        "codex_session_id",
      );
      const stale = lastActivityMs === null || (Date.now() - lastActivityMs > profile.codexReuseWindowMs);
      if (stale && !spec.allow_stale_reuse_reason) {
        const reason = lastActivityMs === null
          ? `resume_session_id ${spec.resume_session_id} has no traceable lane_finished_at in ${state.cwd}/${STATE_DIR_NAME}/receipts`
          : `resume_session_id ${spec.resume_session_id} exceeded the ${Math.round(profile.codexReuseWindowMs / 60_000)}m session reuse window`;
        runtime.diagnostic(`invalid spec: ${reason}`);
        state.errorClass = "spec_invalid";
        state.errorReason = reason;
        state.errorNextAction = "Omit resume_session_id to start a fresh session carrying the defect, contract, prior report, and receipt; or supply a non-empty allow_stale_reuse_reason.";
        return emitReceipt(state);
      }
    } catch (error) {
      const msg = errorMessage(error);
      runtime.diagnostic(`invalid spec: ${msg}`);
      state.errorClass = "spec_invalid";
      state.errorReason = msg;
      return emitReceipt(state);
    }
  }

  progress.sessionId = spec.resume_session_id;
  const release = await acquireRunningMarker(runtime, state, parsedArguments.specPath, progress);
  if (release === null) return 1;
  releaseRunningMarker = release;

  let preamble;
  const preamblePath = spec.mode === "report" ? REPORT_PREAMBLE_PATH : PREAMBLE_PATH;
  try {
    preamble = await readFile(preamblePath, "utf8");
  } catch (error) {
    runtime.diagnostic(`could not read lane preamble ${preamblePath}: ${errorMessage(error)}`);
    return 1;
  }

  if (!parsedArguments.force) {
    try {
      const cooldown = await readCooldown("codex");
      if (cooldown) {
        state.errorClass = "codex_unavailable";
        state.errorReason = `codex lane is in ${cooldown.remaining_sec}s cooldown after ${cooldown.error_class} at ${cooldown.failed_at}`;
        state.errorNextAction = "Wait for cooldown expiry or pass `--force` to override.";
        runtime.diagnostic(state.errorReason);
        return emitReceipt(state);
      }
    } catch (error) {
      runtime.diagnostic(`cooldown check warning: ${errorMessage(error)}`);
    }
  }

  if (!(await codexIsAvailable())) {
    runtime.diagnostic("codex is not available on PATH");
    state.errorClass = "codex_unavailable";
    await recordCooldown("codex", "codex_unavailable").catch(() => {});
    return emitReceipt(state);
  }

  let before;
  try {
    before = await digestFiles(state.cwd, spec.files);
  } catch (error) {
    state.errorClass = "git_status_failed";
    state.errorReason = errorMessage(error);
    return emitReceipt(state);
  }

  try {
    const slug = path.basename(parsedArguments.specPath, ".json");
    const displayTitle = spec.title ?? (deriveTitle(spec.objective) || slug);
    const promptContents = Buffer.from(`[车道] ${displayTitle}\n\n${preamble}\n\n${renderPrompt(spec)}`, "utf8");
    progress.phase = "cli";
    refreshRunningMarker();
    const codexResult = await executeCodex(spec, state.cwd, promptContents);
    state.codexSessionId = codexResult.codexSessionId;
    state.codexFinalMessage = codexResult.codexFinalMessage;
    state.childPid = codexResult.childPid;
    state.childExitCode = codexResult.childExitCode;
    state.processStopped = codexResult.processStopped;
    state.laneFinishedAt = codexResult.laneFinishedAt ?? null;
    state.errorClass = codexResult.errorClass;
    state.endToCloseMs = codexResult.endToCloseMs;
    state.maxIdleMs = codexResult.maxIdleMs;
  } catch (error) {
    runtime.diagnostic(`codex execution failed: ${errorMessage(error)}`);
    state.errorClass = "codex_failed";
  }

  if (interruption.signal.aborted) state.errorClass = "interrupted";
  const shouldVerify = !["preparation_stalled", "timeout", "idle_timeout", "interrupted"].includes(state.errorClass);
  if (shouldVerify) {
    progress.phase = "verifying";
    refreshRunningMarker();
    state.verification = await runVerification(runtime, spec.verification, state.cwd, state.specHash);
  }
  try {
    state.changedFiles = compareFileDigests(before, await digestFiles(state.cwd, spec.files));
  } catch (error) {
    state.errorClass = "git_status_failed";
    state.errorReason = errorMessage(error);
    return emitReceipt(state);
  }
  if (shouldVerify) {
    const verified = state.verification.every((result) => result.exit_code === 0);
    if (spec.mode === "report" && state.changedFiles.length > 0) {
      state.errorClass = "unexpected_diff";
    }
    if (state.errorClass === null) {
      if (!verified) {
        state.errorClass = "verification_failed";
      } else if (spec.mode === "report" && !(state.codexFinalMessage ?? "").trim()) {
        state.errorClass = "empty_report";
      } else if (
        spec.mode === "report"
        && state.scene === "review"
        && parseReviewFindings(state.codexFinalMessage ?? "").verdict === null
      ) {
        state.errorClass = "empty_report";
        state.errorReason = "review report first non-empty line must declare ACCEPT, ACCEPT-WITH-REWORK, or REJECT";
      } else if (spec.mode === "implement"
        && spec.files.length > 0 && state.changedFiles.length === 0) {
        state.errorClass = "no_diff";
      } else {
        state.errorClass = "complete";
      }
    }
  }

  if (state.errorClass === "preparation_stalled") {
    await recordCooldown("codex", state.errorClass).catch(() => {});
  }

  const exitCode = await emitReceipt(state);
  if (exitCode === 0) {
    const resolvedSpecPath = path.resolve(parsedArguments.specPath);
    const pendingDirectory = path.resolve(state.cwd, STATE_DIR_NAME, "pending");
    const relativeSpecPath = path.relative(pendingDirectory, resolvedSpecPath);
    const isPendingSpec = relativeSpecPath !== ""
      && relativeSpecPath !== ".."
      && !relativeSpecPath.startsWith(`..${path.sep}`)
      && !path.isAbsolute(relativeSpecPath);
    if (isPendingSpec) {
      try {
        await unlink(resolvedSpecPath);
        runtime.diagnostic(`cleared pending spec ${resolvedSpecPath}`);
      } catch (error) {
        runtime.diagnostic(`could not clear pending spec ${resolvedSpecPath}: ${errorMessage(error)}`);
      }
    }
  }
    return exitCode;
  } finally {
    await cleanupValidatedTempDiffs(parsedArguments.cleanupFiles, state.rawSpecObjective);
  }
}

const onInterrupt = () => interruption.abort();
process.on("SIGTERM", onInterrupt);
process.on("SIGINT", onInterrupt);
try {
  process.exitCode = await main();
} finally {
  await releaseRunningMarker();
  process.removeListener("SIGTERM", onInterrupt);
  process.removeListener("SIGINT", onInterrupt);
}

if (process.platform === "win32" && runtime.forcedCleanup) {
  await Promise.all([process.stdout, process.stderr].map((stream) => new Promise(
    (resolve, reject) => stream.write("", (error) => error ? reject(error) : resolve()),
  )));
  process.exit(process.exitCode);
}
