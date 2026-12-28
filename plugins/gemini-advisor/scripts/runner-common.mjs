import { spawn } from "node:child_process";
// Cooldown, long-prompt temp-file fallback, and review auto-diff patterns follow agent-cast (MIT).
import { createHash, randomBytes, randomUUID } from "node:crypto";
import { constants, createWriteStream, realpathSync } from "node:fs";
import { access, lstat, mkdir, open, readFile, readdir, readlink, realpath, rename, stat, unlink, writeFile } from "node:fs/promises";
import { homedir, tmpdir } from "node:os";
import path from "node:path";
import { performance } from "node:perf_hooks";
import { fileURLToPath } from "node:url";

export const OUTPUT_TAIL_LENGTH = 2_000;
const LOG_QUEUE_LIMIT = 16 * 1024 * 1024;
const MAX_TIMER_DELAY_MS = 2_147_483_647;
export const PROCESS_GRACE_MS = 2_000;
// A stopped CLI gets this long after SIGINT to close its session before SIGKILL.
export const INTERRUPT_GRACE_MS = 5_000;
export const HEARTBEAT_MS = 60_000;
// Keep in step with hooks/receipt-reminder.py and wait-receipt.mjs.
export const MARKER_STALE_MS = 180_000;
export const COOLDOWN_MS = 300_000;
export const MAX_BRIEF_CHARS = 8_000;
export const INLINE_DIFF_LIMIT_BYTES = 60 * 1024;
export const SAFE_SPEC_HASH_RE = /^(?:[a-f0-9]{8,12}|[a-f0-9]{64})$/i;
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

export const SCENES = ["plan", "work", "review"];
export const MIGRATION_HINT = "Remove unsupported fields and put task context in objective or constraints.";

export function isMainModule(url) {
  if (!process.argv[1]) return false;
  try {
    return realpathSync(fileURLToPath(url)) === realpathSync(path.resolve(process.argv[1]));
  } catch {
    return false;
  }
}

export function guardLane() {
  if (process.env.GEMINI_ADVISOR_LANE_ACTIVE === "1") {
    throw new Error("Recursive dispatch blocked (GEMINI_ADVISOR_LANE_ACTIVE=1)");
  }
}

export async function readSceneTemplate(scene) {
  if (!SCENES.includes(scene)) throw new Error(`scene must be one of: ${SCENES.join(", ")}`);
  const url = new URL(`../skills/orchestration/scenes/${scene}.md`, import.meta.url);
  const text = (await readFile(url, "utf8")).replace(/\r\n/g, "\n");
  const match = /^---\n([\s\S]+?)\n---\n([\s\S]+)$/u.exec(text);
  const fields = Object.create(null);
  for (const line of match?.[1].split("\n") ?? []) {
    const entry = /^([a-z_]+): +(.+)$/.exec(line);
    if (!entry || Object.hasOwn(fields, entry[1])) throw new Error(`Invalid frontmatter in ${scene}.md`);
    fields[entry[1]] = entry[2].trim();
  }
  const dial = /^([\w.-]+)\[([\w-]+)\]$/u;
  const defaults = dial.exec(fields.default_dial);
  if (fields.scene !== scene || fields.mode !== (scene === "work" ? "implement" : "report")
    || !defaults || !dial.test(fields.escalation_dial) || fields.auto_diff !== String(scene === "review")
    || !fields.after || !match[2].trim()) throw new Error(`Invalid frontmatter or body in ${scene}.md`);
  return { ...fields, auto_diff: fields.auto_diff === "true", model: defaults[1], effort: defaults[2], body: match[2].trim() };
}

export function reportVerificationMessage(count) {
  return count ? `Report mode did not run ${count} verification command(s). Pass existing results via files, objective or constraints.`
    : "Report mode does not run verification commands.";
}

export function normalizeFields(input, mode, warnings) {
  for (const key of ["profile", "resume_session_id"]) {
    if (input[key] !== undefined) requireString(input[key], key, { nonEmpty: true });
  }
  for (const key of ["no_diff", "force", "async"]) {
    if (input[key] !== undefined && typeof input[key] !== "boolean") throw new Error(`${key} must be boolean`);
  }
  for (const key of ["timeout_sec", "idle_timeout_sec"]) {
    if (input[key] !== undefined) requirePositiveNumber(input[key], key);
  }
  const result = { ...input, images: input.images === undefined ? [] : input.images };
  requireStringArray(result.images, "images", { nonEmptyItems: true });
  for (const key of ["files", "verification"]) {
    let value = input[key] === undefined ? [] : input[key];
    if (typeof value === "string") {
      warnings.push(`Converted ${key} to a one-item array.`);
      value = [value];
    }
    requireStringArray(value, key, { nonEmptyItems: true });
    result[key] = value;
  }
  for (const key of ["interfaces", "constraints"]) {
    let value = input[key] === undefined ? "" : input[key];
    if (Array.isArray(value)) {
      requireStringArray(value, key, { nonEmptyItems: true });
      value = value.join("\n");
    }
    requireString(value, key);
    result[key] = value;
  }
  result.title = normalizeTitle(input.title, input.objective, warnings);
  const count = input.ignored_verification_count === undefined ? 0 : input.ignored_verification_count;
  if (!Number.isSafeInteger(count) || count < 0 || (mode !== "report" && count)) {
    throw new Error("Invalid ignored_verification_count");
  }
  result.ignored_verification_count = count;
  if (mode === "report" && result.verification.length) {
    result.ignored_verification_count = result.verification.length;
    result.verification = [];
    warnings.push(reportVerificationMessage(result.ignored_verification_count));
  }
  return result;
}

function normalizeTitle(title, objective, warnings) {
  if (title !== undefined) {
    requireString(title, "title");
    const chars = [...title.trim().split(/[\r\n\u2028\u2029]/u).map((line) => line.trim()).filter(Boolean).join(" ")];
    const text = chars.length > 80 ? chars.slice(0, 79).join("") + "…" : chars.join("");
    if (!text || title !== text) warnings.push("Normalized title to a non-empty single line of up to 80 characters.");
    if (text) return text;
  }
  return deriveTitle(objective) || undefined;
}

const TITLE_BOILERPLATE_RE = /^(?:(?:please\s+)?independently\s+review|please\s+(?:review|inspect|check|implement|fix)|re-?verify(?:\s+all)?)\s+/iu;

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
    const cleaned = title.replace(TITLE_BOILERPLATE_RE, "").trim() || title;
    const chars = [...cleaned];
    return chars.length > 24 ? chars.slice(0, 23).join("") + "…" : cleaned;
  }
  return "";
}

export function hashSpec(raw) {
  return createHash("sha256").update(raw).digest("hex");
}

export function createDeadlineTimer(delayMs, callback) {
  const deadline = performance.now() + delayMs;
  let handle;

  const schedule = () => {
    const remaining = deadline - performance.now();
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
    const deadline = performance.now() + delayMs;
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
    finish(performance.now());
  });
  return { done, stop };
}

export async function captureProcess(runtime, command, args, options = {}, timeoutMs = null) {
  const { input, rawOutput, ...spawnOptions } = options;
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
  const buffers = [];
  if (!rawOutput) child.stdout.setEncoding("utf8");
  child.stderr.setEncoding("utf8");
  child.stdout.on("data", (chunk) => {
    if (rawOutput) buffers.push(chunk);
    else stdout += chunk;
  });
  child.stderr.on("data", (chunk) => { stderr += chunk; });
  const result = await lifecycle.done;
  clearTimeout(timer);
  return { code: result.code, stdout: rawOutput ? Buffer.concat(buffers) : stdout, stderr, error: processError ?? result.spawnError };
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
  const deadline = performance.now() + waitMs;
  for (;;) {
    try {
      process.kill(-pid, 0);
    } catch (error) {
      if (error?.code === "ESRCH") return true;
    }
    if (performance.now() >= deadline) return false;
    await new Promise((resolve) => { setTimeout(resolve, 100); });
  }
}

function relativePath(root, file) {
  const rel = path.relative(root, file);
  if (rel === ".." || rel.startsWith(`..${path.sep}`) || path.isAbsolute(rel)) {
    throw new Error(`Path escapes workspace: ${file}`);
  }
  return rel.split(path.sep).join("/");
}

async function inspectPath(root, rel) {
  let file = root;
  for (const part of rel.split("/")) {
    file = path.join(file, part);
    const info = await lstat(file).catch((error) => {
      if (error.code !== "ENOENT") throw error;
      return null;
    });
    if (!info) return null;
    if (info.isSymbolicLink()) relativePath(root, await realpath(file));
  }
  const info = await stat(file);
  if (!(info.mode & 0o444) || (!info.isDirectory() && !info.isFile())) {
    throw new Error(`Cannot read scoped path: ${file}`);
  }
  await access(file, constants.R_OK);
  return info;
}

export async function expandScopedFiles(cwd, entries) {
  requireStringArray(entries, "files", { nonEmptyItems: true });
  const root = await realpath(cwd);
  const paths = new Set();
  const ancestors = new Set();
  async function visit(rel) {
    if (rel.split("/").some((part) => part === ".git" || part === STATE_DIR_NAME)) return;
    const info = await inspectPath(root, rel);
    if (!info?.isDirectory()) {
      paths.add(rel);
      return;
    }
    const dir = await realpath(path.join(root, rel));
    if (ancestors.has(dir)) throw new Error(`Directory cycle: ${rel}`);
    ancestors.add(dir);
    for (const name of await readdir(dir)) await visit(path.posix.join(rel, name));
    ancestors.delete(dir);
  }
  for (const entry of entries) await visit(relativePath(cwd, path.resolve(cwd, entry)));
  return [...paths].sort();
}

async function readScopedFile(cwd, file) {
  try {
    return await readFile(path.join(cwd, file));
  } catch (error) {
    if (error.code === "ENOENT") return null;
    throw error;
  }
}

export async function digestFiles(cwd, files) {
  const digests = [];
  for (const file of await expandScopedFiles(cwd, files)) {
    const bytes = await readScopedFile(cwd, file);
    digests.push([file, bytes === null ? "<deleted>" : hashSpec(bytes)]);
  }
  return Object.fromEntries(digests);
}

export function compareFileDigests(before, after) {
  const files = new Set([...Object.keys(before), ...Object.keys(after)]);
  return [...files].filter((file) => before[file] !== after[file]).sort();
}

export async function readLogTail(logPath, maxBytes = 4096, maxChars = OUTPUT_TAIL_LENGTH) {
  let handle;
  try {
    handle = await open(logPath, "r");
    const { size } = await handle.stat();
    if (!size) return { path: logPath, tail: "" };
    const length = Math.min(size, maxBytes);
    const buffer = Buffer.alloc(length);
    const { bytesRead } = await handle.read(buffer, 0, length, size - length);
    let tail = buffer.toString("utf8", 0, bytesRead);
    const newline = tail.indexOf("\n");
    if (size > maxBytes && newline >= 0 && newline < tail.length - 1) {
      tail = tail.slice(newline + 1);
    }
    return { path: logPath, tail: maxChars ? tail.trim().slice(-maxChars) : "" };
  } catch (error) {
    if (error?.code === "ENOENT") return null;
    return { path: logPath, tail: "", readError: errorMessage(error) };
  } finally {
    await handle?.close();
  }
}

export function formatLogNote(logInfo) {
  if (!logInfo) return "";
  const note = `; stderr log: ${logInfo.path}`;
  if (logInfo.readError) return `${note} (unreadable: ${logInfo.readError})`;
  if (!logInfo.tail) return `${note} (empty)`;
  return `${note}\n--- stderr tail ---\n${logInfo.tail}`;
}

export async function unlinkQuietly(filePath, retries = 5, delayMs = 50, onError = null) {
  for (let attempt = 0; ; attempt++) {
    try {
      await unlink(filePath);
      return;
    } catch (error) {
      if (error?.code === "ENOENT") return;
      if (attempt < retries && ["EBUSY", "EPERM"].includes(error?.code)) {
        await new Promise((resolve) => setTimeout(resolve, delayMs));
        continue;
      }
      onError?.(`Could not remove ${filePath}: ${errorMessage(error)}`);
      return;
    }
  }
}

export async function resolveSpecHash(cwd, input) {
  if (typeof input !== "string" || !SAFE_SPEC_HASH_RE.test(input)) {
    throw new Error("spec_hash must match 8–12 or 64 hexadecimal digits");
  }
  const prefix = input.toLowerCase();
  if (prefix.length === 64) return prefix;
  const matches = new Set();
  for (const dir of ["running", "receipts"]) {
    const entries = await readdir(path.join(cwd, STATE_DIR_NAME, dir), { withFileTypes: true }).catch((error) => {
      if (error.code !== "ENOENT") throw error;
      return [];
    });
    const pattern = dir === "running" ? /^([a-f0-9]{64})\.(?:json|log)$/ : /^([a-f0-9]{64})\.json$/;
    for (const entry of entries) {
      if (!entry.isFile() || !entry.name.startsWith(prefix)) continue;
      const match = pattern.exec(entry.name);
      if (match) matches.add(match[1]);
    }
  }
  if (matches.size > 1) throw new Error(`Ambiguous spec_hash ${prefix}: ${[...matches].sort().join(", ")}`);
  return [...matches][0] ?? null;
}

// Receipts of the runs that created or continued a Codex session.
export async function sessionReceipts(cwd, sessionId) {
  const directory = path.join(cwd, STATE_DIR_NAME, "receipts");
  let entries;
  try {
    entries = await readdir(directory, { withFileTypes: true });
  } catch (error) {
    if (error.code === "ENOENT") return [];
    throw error;
  }
  const receipts = [];
  for (const entry of entries) {
    if (!entry.isFile() || !entry.name.endsWith(".json")) continue;
    try {
      const receipt = JSON.parse(await readFile(path.join(directory, entry.name), "utf8"));
      if (receipt?.codex_session_id === sessionId || receipt?.resumed_from === sessionId) receipts.push(receipt);
    } catch (error) {
      if (error.code !== "ENOENT" && !(error instanceof SyntaxError)) throw error;
    }
  }
  return receipts;
}

export async function countCompletedReviewRounds(cwd, sessionId, ownSpecHash = null) {
  return (await sessionReceipts(cwd, sessionId)).filter((receipt) => receipt.scene === "review"
    && receipt.error_class === "complete" && (ownSpecHash === null || receipt.spec_hash !== ownSpecHash)).length;
}

function formatUntrackedDiff(relPath, contentBuffer) {
  const header = `diff --git a/${relPath} b/${relPath}\nnew file mode 100644\n--- /dev/null\n+++ b/${relPath}\n`;
  if (contentBuffer.includes(0)) {
    return `${header}Binary files /dev/null and b/${relPath} differ\n`;
  }
  const text = decodeDiff(relPath, contentBuffer);
  const lines = text.split("\n");
  if (lines.length > 0 && lines[lines.length - 1] === "") lines.pop();
  if (lines.length === 0) return `${header}@@ -0,0 +0,0 @@\n`;
  const body = lines.map((line) => `+${line}`).join("\n");
  return `${header}@@ -0,0 +1,${lines.length} @@\n${body}\n`;
}

function decodeDiff(file, bytes) {
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch (error) {
    if (!(error instanceof TypeError)) throw error;
    return `${file}: invalid UTF-8 encoding. Inspect the original bytes.`;
  }
}

async function nearestRepository(dir) {
  for (;;) {
    try {
      const info = await stat(path.join(dir, ".git"));
      if (info.isDirectory() || info.isFile()) return dir;
    } catch (error) {
      if (error.code !== "ENOENT") throw error;
    }
    if (path.dirname(dir) === dir) return null;
    dir = path.dirname(dir);
  }
}

async function git(runtime, root, args, allowMissing = false) {
  const result = await captureProcess(runtime, "git", [
    "--no-optional-locks", "--literal-pathspecs", "-C", root, "-c", "core.quotePath=false", ...args,
  ], { rawOutput: true, env: { ...process.env, LC_ALL: "C" } }, 15_000);
  if (!result.error && args[1] === "--is-inside-work-tree" && result.code === 128
    && /^fatal: not a git repository (?:\(|$)/u.test(result.stderr)) return null;
  if (!result.error && allowMissing && result.code === 1) return null;
  if (result.error || result.code !== 0) {
    const detail = result.error ? errorMessage(result.error) : (result.stderr.trim() || `exit ${result.code}`);
    throw new Error(`git ${args[0]} failed in ${root}: ${detail}`);
  }
  return result.stdout;
}

async function collectTreeDiff(runtime, cwd, baseRef) {
  const inside = await git(runtime, cwd, ["rev-parse", "--is-inside-work-tree"]);
  if (inside === null || inside.toString().trim() === "false") return null;
  if (inside.toString().trim() !== "true") throw new Error(`Invalid git rev-parse output in ${cwd}`);
  const ref = baseRef || "HEAD";
  let tree = await git(runtime, cwd, ["rev-parse", "--verify", "--quiet", "--end-of-options", `${ref}^{tree}`], true);
  const unborn = !tree;
  if (unborn) {
    if (ref !== "HEAD") throw new Error(`Invalid Git base ref: ${ref}`);
    const branch = await git(runtime, cwd, ["symbolic-ref", "-q", "HEAD"]);
    if (await git(runtime, cwd, ["show-ref", "--verify", "--quiet", branch.toString().trim()], true)) {
      throw new Error("Cannot resolve HEAD tree");
    }
    tree = await git(runtime, cwd, ["hash-object", "-t", "tree", "--stdin"]);
  }
  const diff = await git(runtime, cwd, ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "--binary",
    tree.toString().trim(), "--", "."]);
  const chunks = diff.length ? [decodeDiff(cwd, diff)] : [];
  const names = await git(runtime, cwd, ["ls-files", "--others", "--exclude-standard", "-z", "--", "."]);
  for (const file of new TextDecoder("utf-8", { fatal: true }).decode(names).split("\0")) {
    if (!file || file.startsWith(`${STATE_DIR_NAME}/`)) continue;
    const absolute = path.resolve(cwd, file);
    relativePath(cwd, absolute);
    const info = await lstat(absolute);
    if (info.isDirectory()) continue;
    if (!info.isFile() && !info.isSymbolicLink()) throw new Error(`Cannot read untracked path: ${file}`);
    const bytes = info.isSymbolicLink() ? await readlink(absolute, { encoding: "buffer" }) : await readFile(absolute);
    chunks.push(formatUntrackedDiff(file, bytes));
  }
  return { chunks, baseRef: unborn ? "empty tree (unborn HEAD)" : ref };
}

async function collectScopedDiff(runtime, cwd, baseRef, files) {
  const chunks = [];
  const refs = new Map();
  const ref = baseRef || "HEAD";
  for (const file of await expandScopedFiles(cwd, files)) {
    const absolute = path.resolve(cwd, file);
    const root = await nearestRepository(path.dirname(absolute));
    if (root && !refs.has(root)) {
      const oid = await git(runtime, root, ["rev-parse", "--verify", "--quiet", "--end-of-options", `${ref}^{tree}`], !baseRef);
      refs.set(root, oid?.toString().trim());
    }
    const tree = refs.get(root);
    const rel = root && relativePath(root, absolute);
    if (tree && (await git(runtime, root, ["ls-tree", "-z", tree, "--", rel])).length) {
      const diff = await git(runtime, root, ["diff", "--no-renames", "--no-ext-diff", "--end-of-options", ref, "--", rel]);
      if (diff.length) chunks.push(`Repository: ${root}\n${decodeDiff(file, diff)}`);
    } else {
      const bytes = await readScopedFile(cwd, file);
      chunks.push(bytes === null ? `${file}: <deleted>` : formatUntrackedDiff(file, bytes));
    }
  }
  return { chunks, baseRef: ref };
}

export async function writeExclusive(file, contents) {
  const handle = await open(file, "wx", 0o600);
  try {
    try {
      await handle.writeFile(contents, "utf8");
    } finally {
      await handle.close();
    }
  } catch (error) {
    await unlink(file);
    throw error;
  }
}

export async function collectReviewDiff(runtime, cwd, baseRef, files = []) {
  const result = files.length ? await collectScopedDiff(runtime, cwd, baseRef, files)
    : await collectTreeDiff(runtime, cwd, baseRef);
  if (!result) return null;
  const { chunks, ...attachment } = result;

  const fullDiff = chunks.join("\n\n");
  const byteLength = Buffer.byteLength(fullDiff, "utf8");
  if (byteLength <= INLINE_DIFF_LIMIT_BYTES) {
    return { ...attachment, inlineText: fullDiff, tempDiffPath: null, byteLength };
  }
  const diffPath = path.join(
    tmpdir(),
    `gemini-advisor-diff-${process.pid}-${randomBytes(8).toString("hex")}.diff`,
  );
  await writeExclusive(diffPath, `${fullDiff}\n`);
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
  const verdict = verdictMatch?.[1] ?? verdictMatch?.[2] ?? firstLine;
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
  const startedMs = performance.now();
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
      `could not write running marker ${markerPath}: ${errorMessage(error)}; the receipt reminder cannot detect this run`,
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
      : `${formatDuration(performance.now() - progress.lastEventAt)} ago`;
    diagnostic(
      `running ${formatDuration(performance.now() - startedMs)}; phase ${progress.phase}; ${progress.events} events; last event ${lastEvent}`,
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
