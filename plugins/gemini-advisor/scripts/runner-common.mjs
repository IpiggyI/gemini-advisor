import { spawn } from "node:child_process";
// Cooldown, long-prompt temp-file fallback, and review auto-diff patterns follow agent-cast (MIT).
import { createHash, randomBytes, randomUUID } from "node:crypto";
import { createWriteStream } from "node:fs";
import { lstat, mkdir, open, readFile, readdir, readlink, realpath, rename, stat, unlink, writeFile } from "node:fs/promises";
import { homedir, tmpdir } from "node:os";
import path from "node:path";

export const OUTPUT_TAIL_LENGTH = 2_000;
const LOG_QUEUE_LIMIT = 16 * 1024 * 1024;
const MAX_TIMER_DELAY_MS = 2_147_483_647;
export const PROCESS_GRACE_MS = 2_000;
// A stopped CLI gets this long after SIGINT to close its session before SIGKILL.
export const INTERRUPT_GRACE_MS = 5_000;
export const HEARTBEAT_MS = 60_000;
// Keep in step with hooks/receipt-gate.py and wait-receipt.mjs.
export const MARKER_STALE_MS = 180_000;
export const COOLDOWN_MS = 300_000;
export const MAX_BRIEF_CHARS = 8_000;
export const INLINE_DIFF_LIMIT_BYTES = 60 * 1024;
export const SAFE_SPEC_HASH_RE = /^[A-Za-z0-9_-]{4,128}$/;
export const TEMP_DIFF_NAME_RE = /^gemini-advisor-diff-\d+-[0-9a-f]{16}\.diff$/;

export const STATE_DIR_NAME = ".gemini-advisor";

export function errorMessage(error) {
  return error instanceof Error ? error.message : String(error);
}

export function requireString(value, name, { nonEmpty = false } = {}) {
  if (typeof value !== "string" || (nonEmpty && value.trim() === "")) {
    throw new Error(`Set ${name} to ${nonEmpty ? "a non-empty string" : "a string"}`);
  }
}

export function requireStringArray(value, name, { nonEmptyItems = false, minLength = 0 } = {}) {
  if (!Array.isArray(value) || value.length < minLength) {
    throw new Error(`Set ${name} to an array of strings with at least ${minLength} item(s)`);
  }
  for (const item of value) {
    requireString(item, `${name} item`, { nonEmpty: nonEmptyItems });
  }
}

export function requirePositiveNumber(value, name) {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) {
    throw new Error(`Set ${name} to a finite number greater than zero`);
  }
}

export function validateTitle(title) {
  requireString(title, "title", { nonEmpty: true });
  if (/[\r\n\u2028\u2029]/u.test(title)) throw new Error("title must fit on one line");
  if ([...title].length > 80) throw new Error("title must contain at most 80 Unicode code points");
}

export function deriveTitle(objective) {
  const lines = objective.split(/\r\n|[\r\n\u2028\u2029]/u);
  const section = lines.findIndex((line) => /^##\s+Task Objective\s*$/u.test(line));
  for (const line of lines.slice(section + 1)) {
    if (section >= 0 && /^##\s+Collected Git Diff\b/u.test(line)) break;
    const text = line.trim();
    if (!text || /^===\s*Round\s+\d+\s*===$/iu.test(text)) continue;
    const title = text.replace(/^(?:#{1,6}\s+|>\s*|(?:[-*+]|\d+[.)])\s+|\[[ xX]\]\s+)+/u, "")
      .replace(/\s+/gu, " ").trim();
    if (!title) continue;
    const chars = [...title];
    return chars.length > 40 ? chars.slice(0, 39).join("") + "…" : title;
  }
  return "";
}

export function hashSpec(raw) {
  return createHash("sha256").update(raw).digest("hex");
}

export function createDeadlineTimer(delayMs, callback) {
  const deadline = Date.now() + delayMs;
  let handle;

  const schedule = () => {
    const remaining = deadline - Date.now();
    if (remaining <= 0) {
      callback();
      return;
    }
    handle = setTimeout(schedule, Math.min(remaining, MAX_TIMER_DELAY_MS));
  };

  schedule();
  return () => clearTimeout(handle);
}

export function monitorProcess(runtime, child, onExit = () => {}) {
  const result = { code: null, signal: null, spawnError: null, stopped: false, closedAt: null };
  let drainTimer;
  let drainDeadline = Infinity;
  let settled = false;
  let resolveDone;
  const done = new Promise((resolve) => { resolveDone = resolve; });
  const finish = (closedAt = null) => {
    if (settled) return;
    settled = true;
    clearTimeout(drainTimer);
    result.closedAt = closedAt;
    if (closedAt === null) {
      runtime.forcedCleanup = true;
      runtime.diagnostic(
        `process ${child.pid ?? "unstarted"} cleanup deadline reached; exit observed: ${result.stopped}; closing pipes, later output will be discarded`,
      );
      for (const stream of child.stdio) stream?.destroy();
      child.unref();
    }
    resolveDone(result);
  };
  const stop = (delayMs = PROCESS_GRACE_MS) => {
    const deadline = Date.now() + delayMs;
    if (settled || deadline >= drainDeadline) return;
    clearTimeout(drainTimer);
    drainDeadline = deadline;
    drainTimer = setTimeout(() => finish(), delayMs);
  };
  child.once("exit", (code, signal) => {
    result.code = code;
    result.signal = signal;
    result.stopped = true;
    onExit(new Date().toISOString());
    stop();
  });
  child.once("error", (error) => {
    result.spawnError = error;
    if (!child.pid) {
      result.stopped = true;
      onExit();
      stop();
    }
  });
  child.once("close", (code, signal) => {
    result.code = code;
    result.signal = signal;
    finish(Date.now());
  });
  return { done, stop };
}

export async function captureProcess(runtime, command, args, options = {}, timeoutMs = null) {
  const { input, ...spawnOptions } = options;
  let child;
  try {
    child = spawn(command, args, { windowsHide: true, ...spawnOptions, stdio: [input === undefined ? "ignore" : "pipe", "pipe", "pipe"] });
  } catch (error) {
    return { code: null, stdout: "", stderr: "", error };
  }

  let stdout = "";
  let stderr = "";
  let processError = null;
  if (child.stdin) {
    child.stdin.on("error", (error) => { processError ??= error; });
    child.stdin.end(input);
  }
  const lifecycle = monitorProcess(runtime, child);
  const timer = timeoutMs === null ? null : setTimeout(() => {
    processError = new Error(`${command} termination deadline reached`);
    lifecycle.stop();
    child.kill("SIGKILL");
  }, timeoutMs);
  child.stdout.setEncoding("utf8");
  child.stderr.setEncoding("utf8");
  child.stdout.on("data", (chunk) => { stdout += chunk; });
  child.stderr.on("data", (chunk) => { stderr += chunk; });
  const result = await lifecycle.done;
  clearTimeout(timer);
  return { code: result.code, stdout, stderr, error: processError ?? result.spawnError };
}

export async function killProcessTree(runtime, child) {
  const { diagnostic } = runtime;
  if (!child.pid) {
    return;
  }

  if (process.platform === "win32") {
    const result = await captureProcess(
      runtime, "taskkill", ["/pid", String(child.pid), "/T", "/F"], {}, PROCESS_GRACE_MS,
    );
    if (result.error || result.code !== 0) {
      diagnostic(`taskkill failed: ${errorMessage(result.error ?? result.stderr.trim())}`);
    }
    return;
  }

  if (!signalProcessGroup(runtime, child, "SIGINT")) return;
  if (await processGroupExits(child.pid, INTERRUPT_GRACE_MS)) return;
  signalProcessGroup(runtime, child, "SIGKILL");
}

// Returns false when the process group is already gone.
export function signalProcessGroup({ diagnostic }, child, signal) {
  try {
    process.kill(-child.pid, signal);
    return true;
  } catch (error) {
    if (error?.code === "ESRCH") return false;
    diagnostic(`process-group ${signal} failed: ${errorMessage(error)}`);
    try {
      child.kill(signal);
    } catch (fallbackError) {
      diagnostic(`child ${signal} failed: ${errorMessage(fallbackError)}`);
    }
    return true;
  }
}

export async function processGroupExits(pid, waitMs) {
  const deadline = Date.now() + waitMs;
  for (;;) {
    try {
      process.kill(-pid, 0);
    } catch (error) {
      if (error?.code === "ESRCH") return true;
    }
    if (Date.now() >= deadline) return false;
    await new Promise((resolve) => { setTimeout(resolve, 100); });
  }
}

export function parseChangedFiles(output) {
  return output.split(/\r?\n/u).flatMap((line) => {
    if (line.length < 4) return [];
    const status = line.slice(0, 2);
    let file = line.slice(3);
    if (status.includes("R") || status.includes("C")) {
      const renameSeparator = file.lastIndexOf(" -> ");
      if (renameSeparator !== -1) {
        file = file.slice(renameSeparator + 4);
      }
    }
    return file === "" ? [] : [file];
  });
}

export async function collectChangedFiles(runtime, cwd) {
  const result = await captureProcess(runtime, "git", ["-C", cwd, "status", "--porcelain"]);
  if (result.error || result.code !== 0) {
    runtime.diagnostic(`git status unavailable: ${errorMessage(result.error ?? result.stderr.trim())}`);
    return { files: [], failed: true };
  }
  return { files: parseChangedFiles(result.stdout), failed: false };
}

function formatUntrackedDiff(relPath, contentBuffer) {
  const header = `diff --git a/${relPath} b/${relPath}\nnew file mode 100644\n--- /dev/null\n+++ b/${relPath}\n`;
  if (contentBuffer.includes(0)) {
    return `${header}Binary files /dev/null and b/${relPath} differ\n`;
  }
  const text = contentBuffer.toString("utf8");
  const lines = text.split("\n");
  if (lines.length > 0 && lines[lines.length - 1] === "") lines.pop();
  if (lines.length === 0) return `${header}@@ -0,0 +0,0 @@\n`;
  const body = lines.map((line) => `+${line}`).join("\n");
  return `${header}@@ -0,0 +1,${lines.length} @@\n${body}\n`;
}

async function git(runtime, root, args, input) {
  const result = await captureProcess(runtime, "git", [
    "--no-optional-locks", "--literal-pathspecs", "-C", root, "-c", "core.quotePath=false", ...args,
  ], { input }, 15_000);
  if (result.error || result.code !== 0) {
    const detail = result.error ? errorMessage(result.error) : (result.stderr.trim() || `exit ${result.code}`);
    throw new Error(`git ${args[0]} failed: ${detail}`);
  }
  return result.stdout;
}

async function repoKey(dir) {
  const key = (await realpath(dir)).replaceAll("\\", "/");
  return process.platform === "win32" ? key.toLowerCase() : key;
}

async function repositoryRoot(runtime, cwd) {
  const result = await captureProcess(runtime, "git", ["-C", cwd, "rev-parse", "--show-toplevel"]);
  if (result.error) throw result.error;
  return repoKey(result.code === 0 && path.isAbsolute(result.stdout.trimEnd()) ? result.stdout.trimEnd() : cwd);
}

async function sessionRepos(runtime, cwd, root) {
  const directories = new Set([path.join(cwd, STATE_DIR_NAME, "state"), path.join(root, STATE_DIR_NAME, "state"),
    path.join(tmpdir(), "gemini-advisor-state")]);
  for (const dir of directories) {
    try {
      const pointer = JSON.parse(await readFile(path.join(dir, "current-baseline.json"), "utf8"));
      const { repos } = JSON.parse(await readFile(path.resolve(dir, pointer.state_file), "utf8"));
      if (!Object.keys(repos).some((key) => key === root || key.startsWith(`${root}/`))) continue;
      for (const [key, { head_oid: oid, dirty }] of Object.entries(repos)) {
        if (!path.isAbsolute(key) || (oid !== null && !/^(?:[a-f0-9]{40}|[a-f0-9]{64})$/u.test(oid))
          || !dirty || typeof dirty !== "object" || Array.isArray(dirty)) {
          throw new Error("Invalid repository baseline");
        }
      }
      return repos;
    } catch (error) {
      if (error.code !== "ENOENT") runtime.diagnostic(`cannot read session baseline: ${errorMessage(error)}`);
    }
  }
  return null;
}

const SKIP_DIRS = new Set([".git", "node_modules", ".venv", "__pycache__", STATE_DIR_NAME]);

async function discoverRepos(root) {
  const roots = new Set();
  async function visit(dir, depth) {
    const entries = await readdir(dir, { withFileTypes: true });
    if (entries.some((entry) => entry.name === ".git" && (entry.isFile() || entry.isDirectory()))) {
      roots.add(await repoKey(dir));
    }
    if (depth === 2) return;
    for (const entry of entries) {
      if (entry.isDirectory() && !entry.isSymbolicLink() && !SKIP_DIRS.has(entry.name)) {
        await visit(path.join(dir, entry.name), depth + 1);
      }
    }
  }
  await visit(root, 0);
  return roots.size ? [...roots] : [root];
}

function pathsForRepo(paths, root, roots) {
  const nested = roots.filter((key) => key.startsWith(`${root}/`)).map((key) => key.slice(root.length + 1));
  return paths.filter((rel) => rel && !rel.endsWith("/") && !rel.startsWith(`${STATE_DIR_NAME}/`)
    && !nested.some((prefix) => rel === prefix || rel.startsWith(`${prefix}/`)));
}

async function worktreeVersions(runtime, root, paths, untracked = new Set()) {
  const versions = new Map();
  const regular = [];
  for (const rel of paths) {
    const file = path.join(root, rel);
    try {
      const info = await lstat(file);
      if (info.isSymbolicLink()) {
        if (!untracked.has(rel)) versions.set(rel, (await git(runtime, root, ["hash-object", "--stdin"], await readlink(file))).trim());
      } else if (info.isFile() && (await repoKey(file)).startsWith(`${root}/`)) {
        regular.push(rel);
      } else if (info.isDirectory() && !untracked.has(rel)) {
        versions.set(rel, "<deleted>");
      }
    } catch (error) {
      if (error.code !== "ENOENT" && error.code !== "ENOTDIR") {
        throw new Error(`cannot inspect ${untracked.has(rel) ? "untracked " : ""}file ${rel}: ${errorMessage(error)}`);
      }
      if (!untracked.has(rel)) versions.set(rel, "<deleted>");
    }
  }
  if (regular.length) {
    const input = regular.map((rel) => JSON.stringify(rel)).join("\n") + "\n";
    const hashes = (await git(runtime, root, ["hash-object", "--stdin-paths"], input)).trim().split("\n");
    if (hashes.length !== regular.length || hashes.some((oid) => !oid)) throw new Error("Missing worktree blob id");
    regular.forEach((rel, i) => versions.set(rel, hashes[i]));
  }
  return versions;
}

export async function collectWorkSnapshot(runtime, cwd) {
  const root = await repositoryRoot(runtime, cwd);
  const roots = await discoverRepos(root);
  const repos = {};
  const files = [];
  for (const key of roots) {
    const output = await git(runtime, key, ["status", "--porcelain", "-z", "--no-renames", "-uall"]);
    const names = output.includes("\0") ? output.split("\0").map((line) => line.slice(3)) : parseChangedFiles(output);
    const paths = pathsForRepo(names, key, roots);
    const versions = await worktreeVersions(runtime, key, paths);
    repos[key] = { files: Object.fromEntries(versions) };
    for (const rel of versions.keys()) files.push(path.relative(root, path.join(key, rel)).replaceAll("\\", "/"));
  }
  return { files, snapshot: { repos } };
}

function objectIds(output, field) {
  const ids = new Map();
  for (const entry of output.split("\0")) {
    const tab = entry.indexOf("\t");
    if (tab < 0) continue;
    const fields = entry.slice(0, tab).split(" ");
    ids.set(entry.slice(tab + 1), fields[field]);
  }
  return ids;
}

async function reviewCandidates(runtime, root, roots, baseline) {
  const { head_oid: base, dirty } = baseline;
  const run = (...args) => git(runtime, root, args);
  const tree = base ?? (await git(runtime, root, ["hash-object", "-t", "tree", "--stdin"], "")).trim();
  const names = ["--no-renames", "--name-only", "-z", tree, "--"];
  const tracked = await run("diff", ...names);
  const staged = await run("diff", "--cached", ...names);
  const untracked = new Set((await run("ls-files", "--others", "--exclude-standard", "-z")).split("\0"));
  const candidates = new Set([...tracked.split("\0"), ...staged.split("\0"), ...untracked]);
  const paths = pathsForRepo([...candidates], root, roots).filter((rel) =>
    !/^(?:\.(?:scratch|memory|trellis|gemini-advisor)\/|docs\/(?:adr|agents)\/|(?:context|agents|gemini)\.md$)/iu.test(rel));
  const versions = await worktreeVersions(runtime, root, paths, untracked);
  const indexIds = objectIds(await run("ls-files", "-s", "-z"), 1);
  const treeIds = objectIds(await run("ls-tree", "-r", "-z", tree), 2);
  const files = Object.create(null);
  const partial = [];
  for (const [rel, worktree] of versions) {
    const original = treeIds.get(rel) ?? "<absent>";
    const before = Object.hasOwn(dirty, rel) ? dirty[rel] : original;
    const index = indexIds.get(rel) ?? null;
    const stagedVersion = index ?? (treeIds.has(rel) ? "<deleted>" : "<absent>");
    const stagedChange = stagedVersion !== original && stagedVersion !== before && stagedVersion !== worktree;
    if (worktree === before && !stagedChange) continue;
    files[rel] = { worktree, index };
    if (stagedChange) partial.push(rel);
  }
  return { files, partial, tree, untracked };
}

async function repoDiff(runtime, root, candidates) {
  const { files, partial, tree, untracked } = candidates;
  const chunks = [];
  const paths = Object.keys(files);
  for (const [names, flags] of [[paths, []], [partial, ["--cached"]]]) {
    for (let i = 0; i < names.length; i += 100) {
      const diff = await git(runtime, root, ["diff", "--no-renames", "--no-ext-diff", ...flags, tree, "--", ...names.slice(i, i + 100)]);
      if (diff) chunks.push((flags.length ? "Staged changes:\n" : "") + diff.trimEnd());
    }
  }
  for (const rel of paths) {
    if (untracked.has(rel)) chunks.push(formatUntrackedDiff(rel, await readFile(path.join(root, rel))).trimEnd());
  }
  return chunks.join("\n\n");
}

async function refBaseline(runtime, root, ref) {
  try {
    const oid = await git(runtime, root, ["rev-parse", "--verify", "--end-of-options", `${ref}^{commit}`]);
    return { head_oid: oid.trim(), dirty: {} };
  } catch (error) {
    if (ref !== "HEAD" || (await git(runtime, root, ["rev-list", "--all", "--max-count=1"])).trim()) throw error;
    return { head_oid: null, dirty: {} };
  }
}

export async function collectReviewDiff(runtime, cwd, baseRef) {
  const root = await repositoryRoot(runtime, cwd);
  const session = baseRef ? null : await sessionRepos(runtime, cwd, root);
  const roots = session ? Object.keys(session) : baseRef ? [root] : await discoverRepos(root);
  const chunks = [];
  const snapshot = { collected_at: new Date().toISOString(), repos: {} };
  for (const key of roots) {
    const baseline = session?.[key] ?? await refBaseline(runtime, key, baseRef || "HEAD");
    const candidates = await reviewCandidates(runtime, key, roots, baseline);
    if (!Object.keys(candidates.files).length) continue;
    const diff = await repoDiff(runtime, key, candidates);
    if (!diff) continue;
    snapshot.repos[key] = { base: baseline.head_oid, files: candidates.files };
    chunks.push(`Repository: ${key} (base: ${baseline.head_oid ?? "<absent>"})\n${diff}`);
  }
  const attachment = { snapshot, fallback: !session && !baseRef, baseRef: baseRef || (session ? "session" : "HEAD") };

  const fullDiff = chunks.join("\n\n");
  const byteLength = Buffer.byteLength(fullDiff, "utf8");
  if (byteLength <= INLINE_DIFF_LIMIT_BYTES) {
    return { ...attachment, inlineText: fullDiff, tempDiffPath: null, byteLength };
  }
  const diffPath = path.join(
    tmpdir(),
    `gemini-advisor-diff-${process.pid}-${randomBytes(8).toString("hex")}.diff`,
  );
  await writeFile(diffPath, `${fullDiff}\n`, { encoding: "utf8", mode: 0o600, flag: "wx" });
  return { ...attachment, inlineText: null, tempDiffPath: diffPath, byteLength };
}

function appendTail(current, chunk) {
  const combined = current + chunk;
  return combined.length <= OUTPUT_TAIL_LENGTH
    ? combined
    : combined.slice(-OUTPUT_TAIL_LENGTH);
}

function openVerificationLog({ diagnostic }, cwd, logPath) {
  const stream = createWriteStream(path.join(cwd, logPath));
  const closed = new Promise((resolve) => { stream.once("close", resolve); });
  let failure = null;
  let fellBehind = false;
  stream.on("error", (error) => { failure ??= error; });
  return {
    write(chunk) {
      if (failure !== null) return;
      stream.write(chunk);
      if (stream.writableLength > LOG_QUEUE_LIMIT) {
        fellBehind = true;
        failure = new Error(`writing fell more than ${LOG_QUEUE_LIMIT} bytes behind the output`);
        stream.destroy();
      }
    },
    async close() {
      stream.end();
      await closed;
      if (failure === null) return logPath;
      diagnostic(`could not write verification log ${logPath}: ${errorMessage(failure)}`);
      if (fellBehind) {
        try {
          await unlink(path.join(cwd, logPath));
        } catch (error) {
          diagnostic(`could not remove partial verification log ${logPath}: ${errorMessage(error)}`);
        }
      }
      return null;
    },
  };
}

async function runVerificationCommand(runtime, command, cwd, logPath) {
  const log = openVerificationLog(runtime, cwd, logPath);
  let outputTail = "";
  const record = (chunk) => {
    outputTail = appendTail(outputTail, chunk);
    log.write(chunk);
  };
  let child;
  try {
    child = spawn(command, { cwd, shell: true, stdio: ["ignore", "pipe", "pipe"], windowsHide: true });
  } catch (error) {
    record(errorMessage(error));
    return { command, exit_code: 1, output_tail: outputTail, output_log: await log.close() };
  }

  const lifecycle = monitorProcess(runtime, child);
  child.stdout.setEncoding("utf8");
  child.stderr.setEncoding("utf8");
  child.stdout.on("data", record);
  child.stderr.on("data", record);
  const result = await lifecycle.done;
  if (result.spawnError) record(errorMessage(result.spawnError));
  return { command, exit_code: result.code ?? 1, output_tail: outputTail, output_log: await log.close() };
}

export async function runVerification(runtime, commands, cwd, specHash) {
  const receiptDirectory = path.join(cwd, STATE_DIR_NAME, "receipts");
  try {
    await mkdir(receiptDirectory, { recursive: true });
  } catch (error) {
    runtime.diagnostic(`could not create receipt directory ${receiptDirectory}: ${errorMessage(error)}`);
  }
  const results = [];
  for (const [index, command] of commands.entries()) {
    const logPath = `${STATE_DIR_NAME}/receipts/${specHash}.verification-${index + 1}.log`;
    results.push(await runVerificationCommand(runtime, command, cwd, logPath));
  }
  return results;
}

export function parseReviewFindings(report) {
  if (typeof report !== "string" || !report.trim()) {
    return { verdict: null, blocking_count: 0, suggestion_count: 0 };
  }
  const lines = report.split(/\r\n|[\r\n\u2028\u2029]/u);
  const firstLine = lines.find((line) => line.trim()).trim();
  const verdictMatch = /^(?:\*\*(ACCEPT-WITH-REWORK|REJECT|ACCEPT)\*\*|(ACCEPT-WITH-REWORK|REJECT|ACCEPT))$/u.exec(firstLine);
  const verdict = verdictMatch?.[1] ?? verdictMatch?.[2] ?? null;
  let blockingCount = 0;
  let suggestionCount = 0;
  let activeSection = null;
  let topListIndent = null;
  let inCodeFence = false;
  let paragraph = false;

  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (trimmed.startsWith("```")) {
      paragraph = false;
      inCodeFence = !inCodeFence;
      continue;
    }
    if (inCodeFence) continue;

    const leadingMatch = /^[ \t]*/.exec(rawLine);
    const leadingIndent = leadingMatch ? leadingMatch[0].replace(/\t/g, "    ").length : 0;

    const bareHeading = /^(blocking|suggestion|rare|阻断|建议|罕见)(?:\s*(?:\([^)]*\)|（[^）]*）))?\s*[:：]?$/iu.exec(trimmed);
    const isListLine = /^(?:[-*+]|\d+[.)])\s+/u.test(trimmed);
    const isHeadingCandidate = !isListLine && (/^#{1,6}\s+/u.test(trimmed) || /^\*\*[^*]+\*\*(?::|：)?$/u.test(trimmed));
    const headingMatch = bareHeading ?? (isHeadingCandidate && /^(?:#{1,6}\s+|\*\*)?([^\n*#]+?)(?:\*\*)?(?::|：)?$/u.exec(trimmed));

    if (headingMatch) {
      paragraph = false;
      const headingText = headingMatch[1].toLowerCase();
      topListIndent = null;
      if (/(?:罕见|\brare\b)/iu.test(headingText)) {
        activeSection = null;
      } else if (/(?:阻断|\bblocking\b)/iu.test(headingText)) {
        activeSection = "blocking";
      } else if (/(?:建议|\bsuggestion\b)/iu.test(headingText)) {
        activeSection = "suggestion";
      } else {
        activeSection = null;
      }
      continue;
    }

    const inlineMatch = /^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)?(?:\*\*|`|\[)?(blocking|suggestion|rare|阻断|建议|罕见)(?:\*\*|`|\])?(?:[ \t]*[:：]|[ \t]+|$)/iu.exec(trimmed);
    if (inlineMatch) {
      paragraph = true;
      if (isListLine && activeSection !== null && topListIndent !== null && leadingIndent > topListIndent) {
        continue;
      }
      if (isListLine && topListIndent === null) topListIndent = leadingIndent;
      const kind = inlineMatch[1].toLowerCase();
      if (kind === "rare" || kind === "罕见") continue;
      if (kind === "blocking" || kind === "阻断") blockingCount += 1;
      else suggestionCount += 1;
      continue;
    }

    if (isListLine && activeSection !== null) {
      paragraph = true;
      if (topListIndent === null || leadingIndent < topListIndent) {
        topListIndent = leadingIndent;
      } else if (leadingIndent > topListIndent) {
        // Nested sub-bullet belongs to the parent finding item.
        continue;
      }
      // Skip explicit "none / 无" placeholders under a section heading.
      const body = trimmed.replace(/^(?:[-*+]|\d+[.)])\s+/u, "").trim();
      if (!/^(?:none|无|暂无|n\/a)\.?$/iu.test(body)) {
        if (activeSection === "blocking") blockingCount += 1;
        else suggestionCount += 1;
      }
      continue;
    }

    if (trimmed === "" || /^---+$/.test(trimmed)) {
      paragraph = false;
      continue;
    }
    if (activeSection === "blocking") {
      if (!paragraph && (topListIndent === null || leadingIndent <= topListIndent)
        && !/^(?:none|无|暂无|n\/a)[.。]?$/iu.test(trimmed)) blockingCount += 1;
      paragraph = true;
      continue;
    }
    if (!/^[ \t]{2,}/.test(rawLine)) {
      activeSection = null;
      topListIndent = null;
    }
  }

  return { verdict, blocking_count: blockingCount, suggestion_count: suggestionCount };
}

export function truncateMarkdown(text, maxChars = MAX_BRIEF_CHARS) {
  if (typeof text !== "string" || text.length <= maxChars) {
    return { text: text ?? "", truncated: false };
  }
  if (maxChars <= 0) {
    return { text: "", truncated: true };
  }
  const trimSurrogate = (limit) => {
    let cut = Math.max(0, Math.min(text.length, limit));
    if (cut > 0 && cut < text.length) {
      const prev = text.charCodeAt(cut - 1);
      const curr = text.charCodeAt(cut);
      if (prev >= 0xd800 && prev <= 0xdbff && curr >= 0xdc00 && curr <= 0xdfff) {
        cut -= 1;
      }
    }
    return cut;
  };
  const suffix = "\n\n...[truncated]";
  if (maxChars <= suffix.length) {
    const shortSuffix = "...";
    if (maxChars <= shortSuffix.length) {
      return { text: text.slice(0, trimSurrogate(maxChars)), truncated: true };
    }
    return { text: `${text.slice(0, trimSurrogate(maxChars - shortSuffix.length))}${shortSuffix}`, truncated: true };
  }
  const fenceClose = "\n```";
  const sliceSafely = (limit) => {
    let cut = trimSurrogate(limit);
    // Prefer breaking cleanly on a paragraph or line boundary when available.
    const slice = text.slice(0, cut);
    const paraBreak = slice.lastIndexOf("\n\n");
    const lineBreak = slice.lastIndexOf("\n");
    if (paraBreak > Math.floor(cut * 0.6)) cut = paraBreak;
    else if (lineBreak > Math.floor(cut * 0.75)) cut = lineBreak;
    return text.slice(0, cut).trimEnd();
  };

  let head = sliceSafely(maxChars - suffix.length);
  if ((head.match(/```/g) ?? []).length % 2 === 1) {
    const maxHeadWithFence = Math.max(0, maxChars - suffix.length - fenceClose.length);
    if (head.length > maxHeadWithFence) {
      head = sliceSafely(maxHeadWithFence);
    }
    if (
      (head.match(/```/g) ?? []).length % 2 === 1
      && head.length + fenceClose.length + suffix.length <= maxChars
    ) {
      head += fenceClose;
    }
  }
  return { text: `${head}${suffix}`, truncated: true };
}

export async function latestLaneActivity(cwd, sessionId, sessionIdKey) {
  const directory = path.join(cwd, STATE_DIR_NAME, "receipts");
  let entries;
  try {
    entries = await readdir(directory, { withFileTypes: true });
  } catch (error) {
    if (error.code === "ENOENT") return null;
    throw new Error(`Make the receipt directory ${directory} readable (${errorMessage(error)})`);
  }
  let latest = null;
  for (const entry of entries) {
    if (!entry.isFile() || !entry.name.endsWith(".json")) continue;
    try {
      const receipt = JSON.parse(await readFile(path.join(directory, entry.name), "utf8"));
      if (receipt?.[sessionIdKey] !== sessionId || typeof receipt.lane_finished_at !== "string") continue;
      const finishedAt = Date.parse(receipt.lane_finished_at);
      if (Number.isFinite(finishedAt) && (latest === null || finishedAt > latest)) latest = finishedAt;
    } catch {
      continue;
    }
  }
  return latest;
}

function formatDuration(ms) {
  const seconds = Math.floor(ms / 1_000);
  return `${Math.floor(seconds / 60)}m${String(seconds % 60).padStart(2, "0")}s`;
}

export async function claimMarker(markerPath, contents) {
  try {
    await writeFile(markerPath, contents, { encoding: "utf8", flag: "wx" });
    return true;
  } catch (error) {
    if (error?.code !== "EEXIST") throw error;
  }
  let file;
  try {
    file = await open(markerPath, "r+");
  } catch (error) {
    if (error.code === "EACCES" || error.code === "EPERM") {
      const { mtimeMs } = await stat(markerPath);
      if (Date.now() - mtimeMs < MARKER_STALE_MS) return false;
    }
    throw error;
  }
  try {
    const { mtimeMs } = await file.stat();
    if (Date.now() - mtimeMs < MARKER_STALE_MS) return false;
    const bytes = Buffer.from(contents, "utf8");
    const { bytesWritten } = await file.write(bytes, 0, bytes.length, 0);
    if (bytesWritten !== bytes.length) throw new Error("incomplete running marker write");
    await file.truncate(bytes.length);
    return true;
  } finally {
    await file.close();
  }
}

export async function acquireRunningMarker(runtime, state, specPath, progress) {
  const { runner, diagnostic, heartbeatMs = HEARTBEAT_MS } = runtime;
  const markerDirectory = path.join(state.cwd, STATE_DIR_NAME, "running");
  const markerPath = path.join(markerDirectory, `${state.specHash}.json`);
  const startedMs = Date.now();
  const render = () => `${JSON.stringify({
    runner,
    pid: process.pid,
    spec: path.resolve(specPath),
    started_at: state.startedAt,
    heartbeat_at: new Date().toISOString(),
    phase: progress.phase,
    events: progress.events,
    session_id: progress.sessionId,
  }, null, 2)}\n`;
  try {
    await mkdir(markerDirectory, { recursive: true });
    if (!(await claimMarker(markerPath, render()))) {
      diagnostic(
        `another runner is running this spec (marker ${markerPath}); wait for that runner to exit instead of starting a second one`,
      );
      return null;
    }
  } catch (error) {
    diagnostic(
      `could not write running marker ${markerPath}: ${errorMessage(error)}; the receipt gate will not see this run`,
    );
    return async () => {};
  }

  let pendingWrite;
  const writeMarker = () => writeFile(markerPath, render(), "utf8").catch((error) => {
    diagnostic(`could not refresh running marker ${markerPath}: ${errorMessage(error)}`);
  });
  const refresh = (immediate = false) => {
    if (pendingWrite && !immediate) return;
    const write = pendingWrite ? pendingWrite.then(writeMarker) : writeMarker();
    pendingWrite = write;
    void write.then(() => {
      if (pendingWrite === write) pendingWrite = undefined;
    });
  };
  runtime.onMarkerReady?.(() => refresh(true));
  const heartbeat = setInterval(() => {
    const lastEvent = progress.lastEventAt === null
      ? "none yet"
      : `${formatDuration(Date.now() - progress.lastEventAt)} ago`;
    diagnostic(
      `running ${formatDuration(Date.now() - startedMs)}; phase ${progress.phase}; ${progress.events} events; last event ${lastEvent}`,
    );
    refresh();
  }, heartbeatMs);
  heartbeat.unref();
  return async () => {
    clearInterval(heartbeat);
    await pendingWrite;
    try {
      await unlink(markerPath);
    } catch (error) {
      diagnostic(`could not remove running marker ${markerPath}: ${errorMessage(error)}`);
    }
  };
}

function cooldownFilePath() {
  return path.join(homedir(), STATE_DIR_NAME, "cooldown.json");
}

async function ignoreMissing(operation) {
  try {
    return await operation();
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
  }
}

export async function readCooldown(lane) {
  const file = cooldownFilePath();
  const raw = await ignoreMissing(() => readFile(file, "utf8"));
  if (raw === undefined) return null;
  let map;
  try {
    map = JSON.parse(raw);
  } catch (error) {
    throw new Error(`Invalid cooldown record ${file}: ${errorMessage(error)}`);
  }
  const entry = map && typeof map === "object" ? map[lane] : null;
  if (!entry) return null;
  const { failed_at, error_class } = entry;
  const timestamp = typeof failed_at === "string" ? Date.parse(failed_at) : NaN;
  if (!Number.isFinite(timestamp) || typeof error_class !== "string" || !error_class.trim()) {
    throw new Error(`Invalid cooldown entry for ${lane} in ${file}`);
  }
  if (timestamp > Date.now() + COOLDOWN_MS) {
    throw new Error(`Invalid cooldown entry for ${lane} in ${file}: failed_at is in the future`);
  }
  const ageMs = Date.now() - timestamp;
  if (ageMs >= COOLDOWN_MS) return null;
  return {
    failed_at,
    error_class,
    remaining_sec: Math.ceil((COOLDOWN_MS - ageMs) / 1_000),
  };
}

export async function recordCooldown(lane, errorClass) {
  const file = cooldownFilePath();
  const directory = path.dirname(file);
  await mkdir(directory, { recursive: true });
  let map = {};
  const existing = await ignoreMissing(() => readFile(file, "utf8"));
  if (existing !== undefined) {
    try {
      const parsed = JSON.parse(existing);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) map = parsed;
    } catch {
      map = {};
    }
  }
  const cutoff = Date.now() - COOLDOWN_MS;
  for (const [key, val] of Object.entries(map)) {
    const ts = typeof val?.failed_at === "string" ? Date.parse(val.failed_at) : NaN;
    if (!Number.isFinite(ts) || ts < cutoff) delete map[key];
  }
  map[lane] = { failed_at: new Date().toISOString(), error_class: errorClass };
  const temporary = path.join(directory, `cooldown-${randomUUID()}.tmp`);
  try {
    await writeFile(temporary, `${JSON.stringify(map, null, 2)}\n`, { flag: "wx", mode: 0o600 });
    await rename(temporary, file);
  } finally {
    await ignoreMissing(() => unlink(temporary));
  }
}
