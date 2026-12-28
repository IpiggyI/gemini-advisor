#!/usr/bin/env node

import { spawn } from "node:child_process";
import { constants } from "node:fs";
import { access, lstat, mkdir, readFile, realpath, stat, unlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { performance } from "node:perf_hooks";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { defaultEffort, isSeries, parseModel, resolveSeries } from "./codex-models.mjs";
import {
  HEARTBEAT_MS,
  INTERRUPT_GRACE_MS,
  PROCESS_GRACE_MS,
  STATE_DIR_NAME,
  TEMP_DIFF_NAME_RE,
  acquireRunningMarker,
  captureProcess,
  compareFileDigests,
  countCompletedReviewRounds,
  createDeadlineTimer,
  digestFiles,
  errorMessage,
  hashSpec,
  killProcessTree,
  guardLane,
  isMainModule,
  MIGRATION_HINT,
  normalizeFields,
  readSceneTemplate,
  monitorProcess,
  parseReviewFindings,
  readCooldown,
  recordCooldown,
  requireString,
  runVerification,
  sessionReceipts,
} from "./runner-common.mjs";

const DEFAULT_IDLE_TIMEOUT_SEC = 600;
const interruption = new AbortController();
const SESSION_TIMEOUT_MS = 30_000;
const CATALOG_TIMEOUT_MS = 30_000;
const LAST_REVIEW_ROUND = 3;
const IS_WINDOWS = process.platform === "win32";
const KNOWN_EFFORTS = new Set(["low", "medium", "high", "xhigh", "max"]);
const KNOWN_SERVICE_TIERS = new Set(["fast"]);
const PREAMBLE_DIR = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
  "skills",
  "orchestration",
);
const PREAMBLE_PATH = path.join(PREAMBLE_DIR, "lane-preamble.md");
const REPORT_PREAMBLE_PATH = path.join(PREAMBLE_DIR, "lane-preamble-report.md");
const SPEC_KEYS = new Set([
  "dispatch_id", "no_diff", "ignored_verification_count", "force",
  "scene",
  "mode",
  "objective",
  "files",
  "interfaces",
  "constraints",
  "verification",
  "model",
  "effort",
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
let completedLogPath = null;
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
      return { specPath, cwd, force, cleanupFiles, error: `unknown argument: ${argument}. ${MIGRATION_HINT}` };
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
      if (cleanupFiles.length) return { specPath, cwd, force, cleanupFiles, error: "--cleanup-file may only be provided once" };
      cleanupFiles.push(value);
    }
    index += 1;
  }

  if (specPath === undefined) {
    return { specPath, cwd, force, cleanupFiles, error: "--spec is required" };
  }
  return { specPath, cwd, force, cleanupFiles, error: null };
}

// The scene dial's effort for a model in the dial's series, otherwise the series default; null for any other name.
function dialEffort(model, scene) {
  return [model, parseModel(model)?.series].includes(scene.model) ? scene.effort : defaultEffort(model);
}

// A continued session keeps the full model id and effort of its latest receipt unless the caller changes them.
async function continueSession({ resume_session_id: id, model, effort }, scene, cwd) {
  const finished = (receipt) => Date.parse(receipt.finished_at) || 0;
  const [last] = (await sessionReceipts(cwd, id))
    .filter((receipt) => typeof receipt.model === "string" && receipt.model)
    .sort((left, right) => finished(right) - finished(left));
  if (!last) {
    if (model && !isSeries(model) && effort) return { model, effort };
    throw new Error(`No receipt under cwd ${cwd} names the model of session ${id}. Pass its full model id as \`model\` (\`--model\`) together with \`effort\` (\`--effort\`), or leave out \`resume_session_id\` (\`--resume\`) to start a fresh session.`);
  }
  if (isSeries(model) && model !== parseModel(last.model)?.series) {
    throw new Error(`Session ${id} ran ${last.model}. To continue it on another series, pass a full model id as \`model\` (\`--model\`); or leave out \`resume_session_id\` (\`--resume\`) to start a fresh session.`);
  }
  const next = model === undefined || isSeries(model) ? last.model : model;
  return { model: next, effort: effort ?? last.effort ?? dialEffort(next, scene) };
}

export async function resolveDial(value, scene, cwd, warnings) {
  const known = {
    model: (name) => defaultEffort(name) !== null,
    effort: (name) => KNOWN_EFFORTS.has(name),
    service_tier: (name) => KNOWN_SERVICE_TIERS.has(name),
  };
  for (const [key, isKnown] of Object.entries(known)) {
    const item = value[key];
    if (item === undefined) continue;
    requireString(item, key, { nonEmpty: true });
    if (/[\r\n\0]/u.test(item) || (IS_WINDOWS && /["^&|<>()%!]/u.test(item))) {
      throw new Error(`Unsafe characters in ${key}`);
    }
    if (!isKnown(item)) warnings.push(`Unknown ${key} ${item}. Passing it through to Codex.`);
  }
  if (value.resume_session_id !== undefined) return continueSession(value, scene, cwd);
  const model = value.model ?? scene.model;
  return { model, effort: value.effort ?? dialEffort(model, scene) };
}

async function normalizeSpec(value, cwd) {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("spec must be a JSON object");
  }
  const unknownKeys = Object.keys(value).filter((key) => !SPEC_KEYS.has(key));
  if (unknownKeys.length) throw new Error(`unknown top-level key(s): ${unknownKeys.join(", ")}. ${MIGRATION_HINT}`);
  const scene = await readSceneTemplate(value.scene);
  if (value.mode !== undefined && value.mode !== scene.mode) {
    throw new Error(`scene ${value.scene} requires mode ${scene.mode}`);
  }
  requireString(value.objective, "objective", { nonEmpty: true });
  if (value.dispatch_id !== undefined) requireString(value.dispatch_id, "dispatch_id", { nonEmpty: true });
  const warnings = [];
  const fields = normalizeFields(value, scene.mode, warnings);
  const dial = await resolveDial(value, scene, cwd, warnings);
  warnings.forEach(runtime.diagnostic);
  return {
    ...fields,
    ...dial,
    mode: scene.mode,
    after: scene.after,
    service_tier: value.service_tier ?? null,
    profile: value.profile ?? null,
    timeout_sec: value.timeout_sec ?? null,
    idle_timeout_sec: value.idle_timeout_sec ?? DEFAULT_IDLE_TIMEOUT_SEC,
    resume_session_id: value.resume_session_id ?? null,
  };
}

export async function resolveAndCheckImages(images, cwd) {
  const resolved = [];
  for (const imagePath of images) {
    const absPath = path.isAbsolute(imagePath) ? imagePath : path.resolve(cwd, imagePath);
    let info;
    try {
      info = await stat(absPath);
      await access(absPath, constants.R_OK);
      if (!(info.mode & 0o444)) throw new Error("no read permission");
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
  if (spec.mode === "implement" && spec.verification.length > 0) {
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
  const result = await captureProcess(runtime, "codex", ["--version"], {
    shell: IS_WINDOWS, env: { ...process.env, GEMINI_ADVISOR_LANE_ACTIVE: "1" },
  });
  return result.error === null && result.code === 0;
}

function ownedPendingSpecPath(cwd, specPath) {
  if (typeof specPath !== "string" || !specPath) return null;
  const resolvedSpecPath = path.resolve(specPath);
  const pendingDirectory = path.resolve(cwd, STATE_DIR_NAME, "pending");
  const relativeSpecPath = path.relative(pendingDirectory, resolvedSpecPath);
  return relativeSpecPath !== ""
    && relativeSpecPath !== ".."
    && !relativeSpecPath.startsWith(`..${path.sep}`)
    && !path.isAbsolute(relativeSpecPath)
    ? resolvedSpecPath
    : null;
}

function modelUnresolvedError(message, causeCode) {
  const error = new Error(message);
  error.causeCode = causeCode;
  return error;
}

async function resolveModel(spec, cwd) {
  if (spec.profile !== null) {
    throw modelUnresolvedError(
      `Codex cannot list the models of a profile, so the ${spec.model} series cannot be resolved with profile ${spec.profile}.`,
      "profile",
    );
  }
  const result = await captureProcess(runtime, "codex", ["debug", "models"], {
    cwd, shell: IS_WINDOWS, signal: interruption.signal, env: { ...process.env, GEMINI_ADVISOR_LANE_ACTIVE: "1" },
  }, CATALOG_TIMEOUT_MS);
  const unread = "Cannot read the Codex model catalog, so the available models are unknown";
  if (result.error || result.code !== 0) {
    const detail = result.error ? errorMessage(result.error) : `exit code ${result.code}: ${result.stderr.trim().slice(-300)}`;
    throw modelUnresolvedError(
      `${unread}: \`codex debug models\` did not succeed within ${CATALOG_TIMEOUT_MS / 1_000} seconds (${detail}).`,
      "catalog_unreadable",
    );
  }
  let catalog;
  try {
    catalog = JSON.parse(result.stdout);
  } catch (error) {
    throw modelUnresolvedError(
      `${unread}: \`codex debug models\` did not print JSON (${errorMessage(error)}).`,
      "catalog_unreadable",
    );
  }
  return resolveSeries(catalog, spec.model, spec.effort);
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
    progress.lastEventAt = observedAt;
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
      state.terminalEventAt = observedAt;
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
  const effortArgs = spec.effort === null ? [] : ["--effort", spec.effort];
  const args = spec.resume_session_id === null
    ? [
      "exec",
      ...profileArgs,
      "--json",
      "--model", spec.model,
      ...effortArgs,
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
      ...effortArgs,
      "--skip-git-repo-check",
      ...imageArgs,
    ];
  if (spec.service_tier !== null) {
    args.push("-c", `service_tier=${spec.service_tier}`);
  }
  // The contract alone governs the lane, so the Codex Advisor plugin is off for this run.
  args.push("-c", "plugins.codex-advisor@codex-advisor.enabled=false");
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
    env: { ...process.env, GEMINI_ADVISOR_LANE_ACTIVE: "1" },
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
    : Math.max(0, Math.round(result.closedAt - state.terminalEventAt));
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

function resumeParam(sessionId) {
  return sessionId ? `\`resume_session_id: "${sessionId}"\` (\`--resume ${sessionId}\`)` : null;
}

function modelUnresolvedNextAction(state) {
  switch (state.modelUnresolvedCause) {
    case "profile":
      return `Delete the pending spec. If the user named this model or profile, stop and ask. Otherwise tell the user and dispatch the contract again with a full model id known for profile ${state.profile} as \`model\` (\`--model\`) and ${state.effort} as \`effort\` (\`--effort\`) (or omit \`profile\` if allowed).`;
    case "catalog_unreadable":
      return "Delete the pending spec. If the user named this model, stop and ask. Otherwise check why `codex debug models` failed; if you already have a verified full model id, tell the user and dispatch the contract again with `model` (`--model`) and `effort` (`--effort`), or stop and ask instead of guessing a model id.";
    case "unsupported_effort":
      return "Delete the pending spec. If the user named this model or effort, stop and ask. Otherwise pick a supported effort listed in reason, tell the user, and dispatch the contract again with the listed full model id as `model` (`--model`) and that `effort` (`--effort`).";
    default:
      return `Delete the pending spec. If the user named this model, stop and ask. Otherwise pick an available model listed in reason, tell the user, and dispatch the contract again with that full model id as \`model\` (\`--model\`) and ${state.effort} as \`effort\` (\`--effort\`) (or an effort the model supports).`;
  }
}

function nextReviewRound(state) {
  if (state.scene !== "review") return null;
  if (state.reviewRound >= LAST_REVIEW_ROUND) {
    return `This was review round ${state.reviewRound}. Start no further round. If a problem is still open, give the user the open problems and the options, and let the user choose.`;
  }
  if (!state.codexSessionId) return null;
  return `If fixes need another review, continue this session: pass \`resume_session_id: "${state.codexSessionId}"\` to the MCP tool, or \`--resume ${state.codexSessionId}\` to dispatch.mjs. If the session has been idle for over an hour, leave that out to start a fresh one.`;
}

function buildDiagnostics(state) {
  let reason = state.errorReason;
  let nextAction = state.errorNextAction;
  const resume = resumeParam(state.codexSessionId);

  switch (state.errorClass) {
    case "complete":
      return { reason: null, next_action: nextReviewRound(state) };
    case "spec_invalid":
      reason ??= "spec validation failed";
      nextAction ??= "Fix the invalid spec field(s) named in reason and re-run.";
      break;
    case "codex_unavailable":
      reason ??= "codex CLI is not available on PATH";
      nextAction ??= "Verify `codex` installation and authentication, or inform the user.";
      break;
    case "model_unresolved":
      nextAction ??= modelUnresolvedNextAction(state);
      break;
    case "preparation_stalled":
      reason ??= "no CLI events observed before startup deadline";
      nextAction ??= "Check codex CLI startup or network health, then retry once.";
      break;
    case "idle_timeout":
      reason ??= `no CLI events for ${state.idleTimeoutSec}s${
        state.maxIdleMs !== null ? ` (observed max_idle_ms=${state.maxIdleMs})` : ""
      }`;
      nextAction ??= resume
        ? `Resume within 1 hour (${resume}) to let Codex finish, or raise \`idle_timeout_sec\`.`
        : "No session id was captured; dispatch a fresh run with a higher `idle_timeout_sec` or inspect stderr diagnostics.";
      break;
    case "timeout":
      reason ??= `wall-clock timeout after ${state.timeoutSec}s`;
      nextAction ??= resume
        ? `Resume within 1 hour (${resume}) to finish work and verification.`
        : "No session id was captured; dispatch a fresh run with a higher `timeout_sec` or inspect stderr diagnostics.";
      break;
    case "interrupted":
      reason ??= "run interrupted by signal";
      nextAction ??= resume
        ? `Resume on an updated spec (${resume}), or start a fresh run.`
        : "No session id was captured; dispatch a fresh run on an updated spec.";
      break;
    case "codex_failed":
      reason ??= `codex CLI exited with status ${state.childExitCode ?? "null"}`;
      nextAction ??= "Inspect stderr diagnostics and retry with an updated spec.";
      break;
    case "verification_failed": {
      reason ??= "one or more verification commands exited non-zero";
      const failedLogs = state.verification
        .filter((item) => item?.exit_code !== 0 && typeof item?.output_log === "string" && item.output_log)
        .map((item) => `\`${item.output_log}\``);
      const logRef = failedLogs.length > 0
        ? failedLogs.join(", ")
        : (state.specHash ? `\`.gemini-advisor/receipts/${state.specHash}.json\`` : "the receipt");
      nextAction ??= resume
        ? `Read ${logRef} and dispatch a follow-up \`work\` run (${resume}), or escalate on capability failure.`
        : `Read ${logRef} and dispatch a follow-up \`work\` run, or escalate on capability failure.`;
      break;
    }
    case "unexpected_diff":
      reason ??= `read-only report run observed changes in ${state.changedFiles.length} file(s)`;
      nextAction ??= "Inspect who modified the changed files; preserve unrelated or user edits, and revert only unintended changes from this run before re-running.";
      break;
    case "empty_report":
      reason ??= "report-mode run produced an empty final message";
      nextAction ??= resume
        ? `Resume (${resume}) or re-run asking explicitly for a structured report.`
        : "Re-run asking explicitly for a structured report.";
      break;
    case "git_status_failed":
      reason ??= "could not read scoped files";
      nextAction ??= "Check scoped paths and read permissions before retrying.";
      break;
    case "no_diff":
      reason ??= "implement run changed no scoped files";
      nextAction ??= "Read GAPS in the report first. If the run stopped on a wrong fact, dispatch a corrected contract. If the defect did not reproduce, tell the user. Otherwise check that the scope names the right files, then retry.";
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
    sceneAfter: null,
    pendingSpecPath: null,
    modelUnresolvedCause: null,
    mode: null,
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
    reviewRound: 1,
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
    after: state.sceneAfter,
    pending_path: state.errorClass !== "complete" ? state.pendingSpecPath : null,
    mode: state.mode,
    ignored_verification_count: state.spec?.ignored_verification_count ?? 0,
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
    no_diff: Boolean(state.spec?.no_diff),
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
  return normalizeSpec(value, state.cwd);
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
  if (process.argv.length === 3 && process.argv[2] === "--help") {
    process.stdout.write("Usage: run-codex.mjs --spec <file> [--cwd <dir>] [--force] [--cleanup-file <path>]\n");
    return 0;
  }
  const state = initialState(new Date().toISOString());
  const parsedArguments = parseArguments(process.argv.slice(2));
  return await runMainWithArgs(state, parsedArguments);
}

async function runMainWithArgs(state, parsedArguments) {
  if (parsedArguments.cwd !== undefined) {
    state.cwd = path.resolve(parsedArguments.cwd);
  }
  state.pendingSpecPath = ownedPendingSpecPath(state.cwd, parsedArguments.specPath);

  if (parsedArguments.error) {
    runtime.diagnostic(parsedArguments.error);
    state.errorClass = "spec_invalid";
    state.errorReason = parsedArguments.error;
    return emitReceipt(state);
  }

  let spec;
  try {
    try {
      guardLane();
      if (parsedArguments.cwd !== undefined) requireString(parsedArguments.cwd, "cwd", { nonEmpty: true });
      if (!(await stat(state.cwd)).isDirectory()) throw new Error("cwd must be a directory");
      spec = await loadSpec(parsedArguments.specPath, state);
      state.scene = spec.scene;
      state.sceneAfter = spec.after;
      state.spec = spec;
      state.mode = spec.mode;
      state.specFiles = spec.files;
      state.service_tier = spec.service_tier;
      state.profile = spec.profile;
      state.codexSessionId = spec.resume_session_id;
      state.resumedFrom = spec.resume_session_id;
      state.idleTimeoutSec = spec.idle_timeout_sec;
      state.timeoutSec = spec.timeout_sec;

      state.modelRequested = spec.model;
      if (!isSeries(spec.model)) state.model = state.modelUsed = spec.model;
      state.effort = spec.effort;
      if (spec.scene === "review" && spec.resume_session_id !== null) {
        state.reviewRound += await countCompletedReviewRounds(state.cwd, spec.resume_session_id, state.specHash);
      }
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

  if (!parsedArguments.force && !spec.force) {
    try {
      const cooldown = await readCooldown("codex");
      if (cooldown) {
        state.errorClass = "codex_unavailable";
        state.errorReason = `codex is in ${cooldown.remaining_sec}s cooldown after ${cooldown.error_class} at ${cooldown.failed_at}`;
        state.errorNextAction = "Wait for cooldown expiry or pass `force: true` (`--force`) to override.";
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

  if (isSeries(spec.model)) {
    try {
      spec.model = await resolveModel(spec, state.cwd);
      state.model = state.modelUsed = spec.model;
    } catch (error) {
      state.errorClass = "model_unresolved";
      state.modelUnresolvedCause = error?.causeCode ?? "catalog_unreadable";
      state.errorReason = errorMessage(error);
    }
    if (interruption.signal.aborted) {
      state.errorClass = "interrupted";
      state.errorReason = null;
    }
    if (state.errorClass !== null) {
      if (state.errorReason) runtime.diagnostic(state.errorReason);
      return emitReceipt(state);
    }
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
    const displayTitle = spec.title ?? slug;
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
  if (shouldVerify && spec.mode === "implement") {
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
    completedLogPath = path.join(state.cwd, STATE_DIR_NAME, "running", `${state.specHash}.log`);
    if (state.pendingSpecPath) {
      try {
        await unlink(state.pendingSpecPath);
        runtime.diagnostic(`cleared pending spec ${state.pendingSpecPath}`);
      } catch (error) {
        runtime.diagnostic(`could not clear pending spec ${state.pendingSpecPath}: ${errorMessage(error)}`);
      }
    }
  }
    return exitCode;
  } finally {
    await cleanupValidatedTempDiffs(parsedArguments.cleanupFiles, state.rawSpecObjective);
  }
}

if (isMainModule(import.meta.url)) {
  const onInterrupt = () => interruption.abort();
  process.on("SIGTERM", onInterrupt);
  process.on("SIGINT", onInterrupt);
  try {
    process.exitCode = await main();
  } finally {
    await releaseRunningMarker();
    if (completedLogPath) {
      await unlink(completedLogPath).catch((error) => {
        if (!["ENOENT", "EBUSY", "EPERM"].includes(error.code)) {
          runtime.diagnostic(`Could not clear stderr log ${completedLogPath}: ${errorMessage(error)}`);
        }
      });
    }
    process.removeListener("SIGTERM", onInterrupt);
    process.removeListener("SIGINT", onInterrupt);
  }

  if (process.platform === "win32" && runtime.forcedCleanup) {
    await Promise.all([process.stdout, process.stderr].map((stream) => new Promise(
      (resolve, reject) => stream.write("", (error) => error ? reject(error) : resolve()),
    )));
    process.exit(process.exitCode);
  }
}
