#!/usr/bin/env node

import { spawn } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { realpathSync } from "node:fs";
import { access, mkdir, readFile, readdir, stat, unlink, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  MARKER_STALE_MS,
  MAX_BRIEF_CHARS,
  SAFE_SPEC_HASH_RE,
  STATE_DIR_NAME,
  collectReviewDiff,
  digestFiles,
  expandScopedFiles,
  deriveTitle,
  errorMessage,
  hashSpec,
  parseReviewFindings,
  requirePositiveNumber,
  requireString,
  truncateMarkdown,
  validateTitle,
} from "./runner-common.mjs";
import { SCENES, loadRoutingProfile, validateSceneSpec } from "./routing-profile.mjs";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
export const PLUGIN_ROOT = path.resolve(SCRIPT_DIR, "..");
export const RUN_CODEX_PATH = path.join(SCRIPT_DIR, "run-codex.mjs");
export const WAIT_RECEIPT_PATH = path.join(SCRIPT_DIR, "wait-receipt.mjs");
const SCENE_DIR = path.join(PLUGIN_ROOT, "skills", "orchestration", "scenes");
const ROUTING_PROFILE_PATH = path.join(PLUGIN_ROOT, "skills", "orchestration", "routing-profile.md");

const ASYNC_STARTUP_WAIT_MS = 3_000;
const ASYNC_POLL_INTERVAL_MS = 50;
const VALID_SERVICE_TIERS = new Set(["fast"]);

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
  return value
    .split(",")
    .map((item) => item.trim())
    .filter((item) => item.length > 0);
}

export function buildAwaitCommand(specHash, cwd) {
  if (typeof specHash !== "string" || !SAFE_SPEC_HASH_RE.test(specHash)) {
    throw new Error("invalid spec_hash");
  }
  return `node "${WAIT_RECEIPT_PATH}" --spec-hash ${specHash.slice(0, 12)} --cwd "${cwd}"`;
}

export function summarizeVerification(verification) {
  const list = Array.isArray(verification) ? verification : [];
  const passed = list.filter((item) => item?.exit_code === 0).length;
  const failed = list.length - passed;
  return {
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

export function formatReceiptSummary(receipt, receiptPath, specHashOverride = null) {
  const reportText = typeof receipt?.report === "string" ? receipt.report : "";
  const excerpt = truncateMarkdown(reportText, MAX_BRIEF_CHARS);
  const findings = receipt?.mode === "report" && receipt?.scene === "review"
    ? parseReviewFindings(reportText)
    : { verdict: null, blocking_count: null, suggestion_count: null };

  return {
    ok: receipt?.error_class === "complete",
    spec_hash: receipt?.spec_hash ?? specHashOverride,
    error_class: receipt?.error_class ?? null,
    reason: receipt?.reason ?? null,
    codex_session_id: receipt?.codex_session_id ?? null,
    model_used: receipt?.model_used ?? receipt?.model ?? null,
    effort: receipt?.effort ?? null,
    scene: receipt?.scene ?? null,
    verdict: receipt?.verdict ?? findings.verdict,
    blocking_count: receipt?.blocking_count ?? findings.blocking_count,
    suggestion_count: receipt?.suggestion_count ?? findings.suggestion_count,
    changed_files: Array.isArray(receipt?.changed_files) ? receipt.changed_files : [],
    verification_summary: summarizeVerification(receipt?.verification),
    report_excerpt: excerpt.text,
    truncated: excerpt.truncated,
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

async function readSceneTemplate(scene) {
  const scenePath = path.join(SCENE_DIR, `${scene}.md`);
  try {
    const content = await readFile(scenePath, "utf8");
    if (!content.trim()) {
      throw new Error(`scene template is empty: ${scenePath}`);
    }
    return content.trim();
  } catch (error) {
    throw new Error(`could not load scene template ${scenePath}: ${errorMessage(error)}`);
  }
}

function normalizeStringList(value, name) {
  if (value === undefined) return [];
  if (!Array.isArray(value)) {
    throw new Error(`${name} must be an array of strings`);
  }
  return value.map((item, idx) => {
    if (typeof item !== "string" || item.trim() === "") {
      throw new Error(`${name}[${idx}] must be a non-empty string`);
    }
    return item.trim();
  });
}

function buildPendingSpec(input, sceneTemplate, diffAttachment, effectiveMode) {
  const sections = [sceneTemplate, `## Task Objective\n${input.objective.trim()}`];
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
  };

  if (input.model !== undefined) spec.model = input.model;
  if (input.effort !== undefined) spec.effort = input.effort;
  if (input.escalate_reason !== undefined) spec.escalate_reason = input.escalate_reason;
  if (input.allow_stale_reuse_reason !== undefined) {
    spec.allow_stale_reuse_reason = input.allow_stale_reuse_reason;
  }
  if (input.images.length > 0) spec.images = input.images;
  if (input.service_tier !== undefined) spec.service_tier = input.service_tier;
  if (input.profile !== undefined) spec.profile = input.profile;
  if (input.timeout_sec !== undefined) spec.timeout_sec = input.timeout_sec;
  if (input.idle_timeout_sec !== undefined) spec.idle_timeout_sec = input.idle_timeout_sec;
  if (input.resume_session_id !== undefined) spec.resume_session_id = input.resume_session_id;
  if (input.title) spec.title = input.title;

  return spec;
}

async function countCompletedReviewRounds(cwd, resumeSessionId) {
  const directory = path.join(cwd, STATE_DIR_NAME, "receipts");
  let entries;
  try {
    entries = await readdir(directory, { withFileTypes: true });
  } catch (error) {
    if (error.code === "ENOENT") return 0;
    throw error;
  }
  let count = 0;
  for (const entry of entries) {
    if (!entry.isFile() || !entry.name.endsWith(".json")) continue;
    try {
      const receipt = JSON.parse(await readFile(path.join(directory, entry.name), "utf8"));
      if (receipt?.scene === "review" && receipt.error_class === "complete"
        && (receipt.codex_session_id === resumeSessionId || receipt.resumed_from === resumeSessionId)) {
        count += 1;
      }
    } catch (error) {
      if (error.code !== "ENOENT" && !(error instanceof SyntaxError)) throw error;
    }
  }
  return count;
}

export async function prepareDispatch(rawInput) {
  const cwd = path.resolve(rawInput.cwd ?? process.cwd());
  const scene = rawInput.scene;
  requireString(scene, "scene", { nonEmpty: true });
  if (!SCENES.includes(scene)) {
    throw new Error(`scene must be one of: ${SCENES.join(", ")}`);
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

  const files = normalizeStringList(rawInput.files, "files");
  const interfaces = rawInput.interfaces === undefined ? "" : rawInput.interfaces;
  requireString(interfaces, "interfaces");
  const constraints = rawInput.constraints === undefined ? "" : rawInput.constraints;
  requireString(constraints, "constraints");
  const verification = normalizeStringList(rawInput.verification, "verification");
  const images = normalizeStringList(rawInput.images, "images");

  if (rawInput.timeout_sec !== undefined) requirePositiveNumber(rawInput.timeout_sec, "timeout_sec");
  if (rawInput.idle_timeout_sec !== undefined) {
    requirePositiveNumber(rawInput.idle_timeout_sec, "idle_timeout_sec");
  }
  if (rawInput.service_tier !== undefined) {
    requireString(rawInput.service_tier, "service_tier");
    if (!VALID_SERVICE_TIERS.has(rawInput.service_tier)) {
      throw new Error(`service_tier must be one of: ${[...VALID_SERVICE_TIERS].join(", ")}`);
    }
  }
  if (rawInput.profile !== undefined) requireString(rawInput.profile, "profile", { nonEmpty: true });
  if (rawInput.title !== undefined) validateTitle(rawInput.title);
  const effectiveTitle = rawInput.title ?? deriveTitle(objective);
  if (rawInput.resume_session_id !== undefined) {
    requireString(rawInput.resume_session_id, "resume_session_id", { nonEmpty: true });
  }
  if (rawInput.allow_stale_reuse_reason !== undefined) {
    requireString(rawInput.allow_stale_reuse_reason, "allow_stale_reuse_reason", { nonEmpty: true });
  }

  const profile = await loadRoutingProfile(ROUTING_PROFILE_PATH);
  const verdict = validateSceneSpec(
    {
      scene,
      model: rawInput.model,
      effort: rawInput.effort,
      escalateReason: rawInput.escalate_reason,
    },
    profile,
  );
  if (!verdict.valid) {
    throw new Error(verdict.message);
  }
  if (scene === "review" && rawInput.resume_session_id !== undefined) {
    const rounds = await countCompletedReviewRounds(cwd, rawInput.resume_session_id);
    if (rounds >= 1 && objective.trimStart().split(/[\r\n\u2028\u2029]/u, 1)[0].trim() !== "=== Round 2 ===") {
      objective = `=== Round 2 ===\n${objective}`;
    }
  }
  if (verdict.effectiveMode === "implement" && verification.length === 0) {
    throw new Error("scene work requires at least one non-empty verification command");
  }

  const sceneTemplate = await readSceneTemplate(scene);

  if (rawInput.plan_id !== undefined) requireString(rawInput.plan_id, "plan_id", { nonEmpty: true });
  const metadata = {
    plan_id: rawInput.plan_id ?? null,
    unit_names: rawInput.unit_names === undefined ? null : normalizeStringList(rawInput.unit_names, "unit_names"),
    no_diff: rawInput.no_diff === true,
  };
  if (scene === "review") {
    metadata.review_files = await expandScopedFiles(cwd, files);
    if (!metadata.no_diff && !metadata.review_files.length) throw new Error("Review requires non-empty files for diff");
    metadata.review_sha256 = await digestFiles(cwd, metadata.review_files);
    const missing = metadata.review_files.filter((file) => metadata.review_sha256[file] === "<deleted>");
    if (metadata.no_diff && missing.length) throw new Error(`no_diff cannot skip deleted files: ${missing.join(", ")}`);
    metadata.review_frozen_at = new Date().toISOString();
  }
  let diffAttachment = { inlineText: "", tempDiffPath: null, byteLength: 0, baseRef: null };
  const wantsDiff =
    scene === "review" &&
    rawInput.no_diff !== true &&
    (rawInput.diff_ref !== undefined || !/diff --git/m.test(objective));
  if (wantsDiff) {
    diffAttachment = await collectReviewDiff(runtime, cwd, rawInput.diff_ref?.trim(), metadata.review_files);
  }

  try {
    const normalizedInput = {
      scene,
      objective,
      files,
      interfaces,
      constraints,
      verification,
      images,
      model: rawInput.model,
      effort: rawInput.effort,
      escalate_reason: rawInput.escalate_reason,
      allow_stale_reuse_reason: rawInput.allow_stale_reuse_reason,
      service_tier: rawInput.service_tier,
      profile: rawInput.profile,
      timeout_sec: rawInput.timeout_sec,
      idle_timeout_sec: rawInput.idle_timeout_sec,
      resume_session_id: rawInput.resume_session_id,
      title: effectiveTitle,
    };

    const spec = buildPendingSpec(
      normalizedInput,
      sceneTemplate,
      diffAttachment,
      verdict.effectiveMode,
    );
    Object.assign(spec, metadata);
    const pendingDir = path.join(cwd, STATE_DIR_NAME, "pending");
    await mkdir(pendingDir, { recursive: true });
    const slug = makeSlug(scene, rawInput.title, objective);
    const pendingPath = path.join(pendingDir, `${slug}.json`);
    const specText = `${JSON.stringify(spec, null, 2)}\n`;
    const specHash = hashSpec(Buffer.from(specText, "utf8"));
    const runningMarker = path.join(cwd, STATE_DIR_NAME, "running", `${specHash}.json`);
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
    await writeFile(pendingPath, specText, "utf8");

    return {
      cwd,
      specHash,
      pendingPath,
      runningMarker,
      receiptPath,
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

export async function launchAsyncRun(rawInput) {
  const prepared = await prepareDispatch(rawInput);
  const cleanupTempDiff = async () => {
    if (prepared.tempDiffPath) {
      await unlink(prepared.tempDiffPath).catch(() => {});
    }
  };
  const startupWaitMs =
    typeof rawInput.startup_wait_ms === "number" && Number.isFinite(rawInput.startup_wait_ms) && rawInput.startup_wait_ms > 0
      ? Math.min(rawInput.startup_wait_ms, ASYNC_STARTUP_WAIT_MS)
      : ASYNC_STARTUP_WAIT_MS;

  try {
    const args = buildRunCodexArgs(prepared);
    const child = spawn(process.execPath, args, {
      cwd: prepared.cwd,
      detached: true,
      stdio: "ignore",
      windowsHide: true,
    });

    let spawnError = null;
    let earlyExitCode = null;
    child.once("error", (error) => {
      spawnError = error;
    });
    child.once("exit", (code) => {
      earlyExitCode = code ?? 1;
    });
    child.unref();

    const deadline =
      typeof rawInput.deadline_ms === "number" && Number.isFinite(rawInput.deadline_ms)
        ? Math.min(Date.now() + startupWaitMs, rawInput.deadline_ms)
        : Date.now() + startupWaitMs;
    while (Date.now() < deadline) {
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
      throw new Error(`run-codex.mjs exited early with code ${earlyExitCode} without receipt or running marker`);
    }

    return {
      ok: true,
      mode: "async",
      status: receiptReady ? "completed" : "running",
      spec_hash: prepared.specHash,
      pending_path: prepared.pendingPath,
      running_marker: prepared.runningMarker,
      receipt_path: prepared.receiptPath,
      await_command: prepared.awaitCommand,
    };
  } catch (error) {
    await cleanupTempDiff();
    throw error;
  }
}

async function runSyncDispatch(rawInput) {
  const prepared = await prepareDispatch(rawInput);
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
    if (summary.next_action) {
      process.stderr.write(`[Next] ${summary.next_action}\n`);
    }
    return code === 0 && receipt?.error_class === "complete" ? 0 : 1;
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

  const valueFlags = new Set([
    "--scene",
    "--cwd",
    "--objective",
    "--objective-file",
    "--files",
    "--plan-id",
    "--unit-names",
    "--interfaces",
    "--constraints",
    "--verification",
    "--images",
    "--resume",
    "--model",
    "--effort",
    "--escalate-reason",
    "--allow-stale-reuse-reason",
    "--title",
    "--timeout-sec",
    "--idle-timeout-sec",
    "--service-tier",
    "--profile",
  ]);

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--async") {
      input.async = true;
      continue;
    }
    if (arg === "--force") {
      input.force = true;
      continue;
    }
    if (arg === "--no-diff") {
      input.no_diff = true;
      continue;
    }
    if (arg === "--diff") {
      const next = argv[i + 1];
      if (next && !next.startsWith("--")) {
        input.diff_ref = next;
        i += 1;
      } else {
        input.diff_ref = "";
      }
      continue;
    }
    if (!valueFlags.has(arg)) {
      error = `unknown argument: ${arg}`;
      break;
    }
    const val = argv[i + 1];
    const allowLeadingDashes = [
      "--objective",
      "--interfaces",
      "--constraints",
      "--verification",
      "--escalate-reason",
      "--allow-stale-reuse-reason",
      "--title",
    ].includes(arg);
    if (val === undefined || (!allowLeadingDashes && val.startsWith("--"))) {
      error = `missing value for ${arg}`;
      break;
    }
    i += 1;

    switch (arg) {
      case "--scene":
        input.scene = val;
        break;
      case "--cwd":
        input.cwd = val;
        break;
      case "--objective":
        input.objective = val;
        break;
      case "--objective-file":
        input.objective_file = val;
        break;
      case "--plan-id":
        input.plan_id = val;
        break;
      case "--unit-names":
        (input.unit_names ??= []).push(...splitCsvItems(val));
        break;
      case "--files":
        input.files.push(...splitCsvItems(val));
        break;
      case "--interfaces":
        input.interfaces = val;
        break;
      case "--constraints":
        input.constraints = val;
        break;
      case "--verification":
        if (val.trim()) input.verification.push(val);
        break;
      case "--images":
        input.images.push(...splitCsvItems(val));
        break;
      case "--resume":
        input.resume_session_id = val;
        break;
      case "--model":
        input.model = val;
        break;
      case "--effort":
        input.effort = val;
        break;
      case "--escalate-reason":
        input.escalate_reason = val;
        break;
      case "--allow-stale-reuse-reason":
        input.allow_stale_reuse_reason = val;
        break;
      case "--title":
        input.title = val;
        break;
      case "--timeout-sec":
        input.timeout_sec = Number(val);
        break;
      case "--idle-timeout-sec":
        input.idle_timeout_sec = Number(val);
        break;
      case "--service-tier":
        input.service_tier = val;
        break;
      case "--profile":
        input.profile = val;
        break;
    }
  }

  return { input, error };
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
  const { input, error } = parseCliArgs(process.argv.slice(2));
  if (error) {
    runtime.diagnostic(error);
    process.stdout.write(`${JSON.stringify({ ok: false, error }, null, 2)}\n`);
    return 1;
  }

  try {
    if (input.async) {
      const payload = await launchAsyncRun(input);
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

if (isMainModule()) {
  process.exitCode = await main();
}
