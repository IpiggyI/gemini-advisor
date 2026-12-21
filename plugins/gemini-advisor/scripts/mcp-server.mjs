#!/usr/bin/env node

import { access, readFile, readdir, stat } from "node:fs/promises";
import { homedir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import {
  MARKER_STALE_MS,
  SAFE_SPEC_HASH_RE,
  resolveSpecHash,
  STATE_DIR_NAME,
  captureProcess,
  errorMessage,
  hashSpec,
  readCooldown,
} from "./runner-common.mjs";
import { SCENES, parseRoutingProfile } from "./routing-profile.mjs";
import {
  PLUGIN_ROOT,
  buildAwaitCommand,
  formatReceiptSummary,
  launchAsyncRun,
} from "./dispatch.mjs";
import { waitForReceipt } from "./wait-receipt.mjs";

const DEFAULT_SYNC_WAIT_MS = 50_000;
const MAX_SYNC_WAIT_MS = 55_000;
const IS_WINDOWS = process.platform === "win32";
const PLUGIN_JSON_PATH = path.join(PLUGIN_ROOT, "plugin.json");
const ROUTING_PROFILE_PATH = path.join(PLUGIN_ROOT, "skills", "orchestration", "routing-profile.md");
const SCENES_DIR = path.join(PLUGIN_ROOT, "skills", "orchestration", "scenes");

const runtime = {
  runner: "mcp-server",
  diagnostic(message) {
    process.stderr.write(`[mcp-server] ${message}\n`);
  },
};

function resolveSyncWaitMs() {
  const raw = process.env.GEMINI_ADVISOR_MCP_SYNC_WAIT_MS;
  if (!raw) return DEFAULT_SYNC_WAIT_MS;
  const num = Number(raw);
  return Number.isFinite(num) && num > 0 ? Math.min(num, MAX_SYNC_WAIT_MS) : DEFAULT_SYNC_WAIT_MS;
}

async function readPluginVersion() {
  try {
    const parsed = JSON.parse(await readFile(PLUGIN_JSON_PATH, "utf8"));
    return typeof parsed?.version === "string" ? parsed.version : "0.0.0";
  } catch {
    return "0.0.0";
  }
}

async function exists(targetPath) {
  try {
    await access(targetPath);
    return true;
  } catch {
    return false;
  }
}

function firstLine(text) {
  return String(text ?? "").trim().split(/\r?\n/)[0] || null;
}

async function probeBinary(command, args) {
  const res = await captureProcess(
    runtime,
    command,
    args,
    { shell: IS_WINDOWS },
    5_000,
  );
  if (res.error || res.code !== 0) {
    return {
      available: false,
      command,
      version: null,
      error: res.error ? errorMessage(res.error) : (firstLine(res.stderr) || `exit ${res.code}`),
    };
  }
  return {
    available: true,
    command,
    version: firstLine(res.stdout) || firstLine(res.stderr),
    error: null,
  };
}

const TOOLS = [
  {
    name: "advisor_dispatch",
    description:
      "Dispatch a structured Codex scene task (`plan`, `check`, `work`, or `review`). Prefer the default `async: true`, returning immediately with `spec_hash` and `await_command`.",
    annotations: { readOnlyHint: false },
    inputSchema: {
      type: "object",
      additionalProperties: false,
      required: ["scene", "objective"],
      properties: {
        scene: { type: "string", enum: ["plan", "check", "work", "review"] },
        cwd: { type: "string" },
        objective: { type: "string" },
        plan_id: { type: "string" },
        unit_names: { type: "array", items: { type: "string" } },
        files: { type: "array", items: { type: "string" } },
        interfaces: { type: "string" },
        constraints: { type: "string" },
        verification: { type: "array", items: { type: "string" } },
        images: { type: "array", items: { type: "string" } },
        resume_session_id: { type: "string" },
        model: { type: "string" },
        effort: { type: "string" },
        escalate_reason: { type: "string" },
        allow_stale_reuse_reason: { type: "string" },
        title: {
          type: "string",
          description: "Recommended: concise Chinese title for the Codex session list (6-14 chars, topic + action, e.g. '页面补丁移植与适配'; no file paths or English boilerplate). Hard limit: single line of up to 80 Unicode code points. When omitted, a fallback up to 24 chars is derived from the objective.",
        },
        timeout_sec: { type: "number" },
        idle_timeout_sec: { type: "number" },
        service_tier: { type: "string", enum: ["fast"] },
        profile: { type: "string" },
        diff_ref: { type: "string", description: "Override HEAD for review." },
        no_diff: { type: "boolean" },
        async: { type: "boolean", default: true },
        force: { type: "boolean", default: false },
      },
    },
  },
  {
    name: "advisor_review",
    description:
      "Run a read-only Codex code/plan/architecture review for scoped files against HEAD. Set `base_ref` to override it. Put already-run verification commands and results in `constraints`. Prefer the default `async: true`.",
    annotations: { readOnlyHint: true },
    inputSchema: {
      type: "object",
      additionalProperties: false,
      required: ["objective"],
      properties: {
        cwd: { type: "string" },
        objective: { type: "string" },
        plan_id: { type: "string" },
        unit_names: { type: "array", items: { type: "string" } },
        base_ref: { type: "string" },
        files: { type: "array", items: { type: "string" } },
        interfaces: { type: "string" },
        constraints: {
          type: "string",
          description:
            "Invariants, environment limits, and already-run verification commands and results (this tool stays read-only and accepts no executable `verification` parameter).",
        },
        images: { type: "array", items: { type: "string" } },
        resume_session_id: { type: "string" },
        model: { type: "string" },
        effort: { type: "string" },
        escalate_reason: { type: "string" },
        allow_stale_reuse_reason: { type: "string" },
        title: {
          type: "string",
          description: "Recommended: concise Chinese title for the Codex session list (6-14 chars, topic + action, e.g. '页面补丁移植与适配'; no file paths or English boilerplate). Hard limit: single line of up to 80 Unicode code points. When omitted, a fallback up to 24 chars is derived from the objective.",
        },
        timeout_sec: { type: "number" },
        idle_timeout_sec: { type: "number" },
        no_diff: { type: "boolean" },
        async: { type: "boolean", default: true },
        force: { type: "boolean", default: false },
      },
    },
  },
  {
    name: "advisor_status",
    description: "Inspect read-only `.gemini-advisor` running markers, receipts, and cooldown state in the workspace.",
    annotations: { readOnlyHint: true },
    inputSchema: {
      type: "object",
      additionalProperties: false,
      required: ["cwd"],
      properties: {
        cwd: { type: "string" },
        spec_hash: { type: "string" },
      },
    },
  },
  {
    name: "advisor_doctor",
    description:
      "Run read-only environment diagnostics (binary versions, routing profile, scene templates, cooldown). Never executes `codex exec` or returns environment variable values.",
    annotations: { readOnlyHint: true },
    inputSchema: {
      type: "object",
      additionalProperties: false,
      properties: {
        cwd: { type: "string" },
      },
    },
  },
];

function validateToolArguments(toolDefinition, args) {
  if (args === null || typeof args !== "object" || Array.isArray(args)) {
    throw new Error("arguments must be a JSON object");
  }
  const { properties, required = [] } = toolDefinition.inputSchema;
  for (const key of Object.keys(args)) {
    if (!Object.hasOwn(properties, key)) {
      const hint = key === "session_id" ? ". Use resume_session_id" : "";
      throw new Error(`Unknown argument for ${toolDefinition.name}: ${key}${hint}`);
    }
    const { type, items, enum: choices } = properties[key];
    const value = args[key];
    if (type === "array" ? !Array.isArray(value) || value.some((item) => typeof item !== items.type)
      : typeof value !== type) throw new Error(`${key} must be ${items ? `${items.type}[]` : type}`);
    if (choices && !choices.includes(value)) throw new Error(`${key} must be one of: ${choices.join(", ")}`);
  }
  for (const key of required) {
    if (!Object.hasOwn(args, key)) throw new Error(`Missing required argument: ${key}`);
  }
  if (args.cwd !== undefined && !args.cwd.trim()) throw new Error("cwd must be a non-empty string");
}

async function handleDispatchTool(args, signal) {
  const isAsync = args.async !== false;
  const syncWaitMs = isAsync ? null : resolveSyncWaitMs();
  const startedAt = Date.now();
  const deadline = isAsync ? null : startedAt + syncWaitMs;
  const launchPayload = await launchAsyncRun({
    scene: args.scene,
    cwd: args.cwd,
    objective: args.objective,
    plan_id: args.plan_id,
    unit_names: args.unit_names,
    files: args.files,
    interfaces: args.interfaces,
    constraints: args.constraints,
    verification: args.verification,
    images: args.images,
    resume_session_id: args.resume_session_id,
    model: args.model,
    effort: args.effort,
    escalate_reason: args.escalate_reason,
    allow_stale_reuse_reason: args.allow_stale_reuse_reason,
    title: args.title,
    timeout_sec: args.timeout_sec,
    idle_timeout_sec: args.idle_timeout_sec,
    service_tier: args.service_tier,
    profile: args.profile,
    diff_ref: args.diff_ref,
    no_diff: args.no_diff,
    force: Boolean(args.force),
    startup_wait_ms: isAsync ? undefined : Math.min(3_000, Math.max(1, syncWaitMs)),
    deadline_ms: isAsync ? undefined : deadline,
  });

  if (isAsync) {
    return {
      isError: false,
      data: launchPayload,
    };
  }

  const resolvedCwd = args.cwd ?? process.cwd();
  const remainingWaitMs = deadline - Date.now();
  if (remainingWaitMs <= 0) {
    if (launchPayload.status === "completed") {
      try {
        const receipt = JSON.parse(await readFile(launchPayload.receipt_path, "utf8"));
        const summary = formatReceiptSummary(receipt, launchPayload.receipt_path, launchPayload.spec_hash);
        return {
          isError: !summary.ok,
          data: {
            status: "completed",
            mode: "sync",
            ...summary,
          },
        };
      } catch {
        // Fall through to running_in_background if the receipt is still being finalized.
      }
    }
    return {
      isError: false,
      data: {
        ok: true,
        status: "running_in_background",
        sync_wait_ms: syncWaitMs,
        spec_hash: launchPayload.spec_hash,
        pending_path: launchPayload.pending_path,
        running_marker: launchPayload.running_marker,
        receipt_path: launchPayload.receipt_path,
        await_command: launchPayload.await_command,
      },
    };
  }

  const waited = await waitForReceipt({
    specHash: launchPayload.spec_hash,
    cwd: resolvedCwd,
    timeoutMs: remainingWaitMs,
    pollMs: Math.min(250, Math.max(10, remainingWaitMs)),
    signal,
  });

  if (waited.status === "completed") {
    return {
      isError: !waited.summary.ok,
      data: {
        status: "completed",
        mode: "sync",
        ...waited.summary,
      },
    };
  }

  if (waited.status === "timed_out") {
    return {
      isError: false,
      data: {
        ok: true,
        status: "running_in_background",
        sync_wait_ms: syncWaitMs,
        spec_hash: launchPayload.spec_hash,
        pending_path: launchPayload.pending_path,
        running_marker: launchPayload.running_marker,
        receipt_path: launchPayload.receipt_path,
        await_command: launchPayload.await_command,
      },
    };
  }

  return {
    isError: true,
    data: {
      ok: false,
      status: waited.status,
      error: waited.error,
      spec_hash: launchPayload.spec_hash,
      receipt_path: launchPayload.receipt_path,
      await_command: launchPayload.await_command,
    },
  };
}

async function handleStatusTool(args) {
  const cwd = path.resolve(args?.cwd ?? process.cwd());
  const stateRoot = path.join(cwd, STATE_DIR_NAME);
  const cooldown = await readCooldown("codex").catch(() => null);

  if (args.spec_hash !== undefined) {
    const specHash = await resolveSpecHash(cwd, args.spec_hash);
    if (!specHash) {
      return { isError: false, data: { status: "not_found", cwd, spec_hash: args.spec_hash, receipt_path: null, cooldown } };
    }
    const receiptPath = path.join(stateRoot, "receipts", `${specHash}.json`);
    const markerPath = path.join(stateRoot, "running", `${specHash}.json`);

    try {
      const receipt = JSON.parse(await readFile(receiptPath, "utf8"));
      return {
        isError: false,
        data: {
          status: "completed",
          cwd,
          cooldown,
          ...formatReceiptSummary(receipt, receiptPath, specHash),
        },
      };
    } catch (error) {
      if (error?.code !== "ENOENT") throw error;
    }

    try {
      const markerStat = await stat(markerPath);
      const marker = JSON.parse(await readFile(markerPath, "utf8"));
      const ageMs = Date.now() - markerStat.mtimeMs;
      return {
        isError: false,
        data: {
          status: ageMs >= MARKER_STALE_MS ? "stale" : "running",
          cwd,
          spec_hash: specHash,
          age_sec: Math.round(ageMs / 1000),
          running_marker: markerPath,
          receipt_path: receiptPath,
          await_command: buildAwaitCommand(specHash, cwd),
          marker: {
            runner: marker?.runner ?? null,
            pid: marker?.pid ?? null,
            started_at: marker?.started_at ?? null,
            heartbeat_at: marker?.heartbeat_at ?? null,
            phase: marker?.phase ?? null,
            events: marker?.events ?? null,
            session_id: marker?.session_id ?? null,
          },
          cooldown,
        },
      };
    } catch (error) {
      if (error?.code !== "ENOENT") throw error;
    }

    return {
      isError: false,
      data: {
        status: "not_found",
        cwd,
        spec_hash: specHash,
        receipt_path: receiptPath,
        cooldown,
      },
    };
  }

  const runningEntries = [];
  const runningDir = path.join(stateRoot, "running");
  try {
    const entries = await readdir(runningDir, { withFileTypes: true });
    for (const entry of entries) {
      if (!entry.isFile() || !entry.name.endsWith(".json")) continue;
      const fullPath = path.join(runningDir, entry.name);
      try {
        const info = await stat(fullPath);
        const data = JSON.parse(await readFile(fullPath, "utf8"));
        const specHash = entry.name.slice(0, -5);
        const safeHash = SAFE_SPEC_HASH_RE.test(specHash) ? specHash : null;
        runningEntries.push({
          spec_hash: specHash,
          stale: Date.now() - info.mtimeMs >= MARKER_STALE_MS,
          age_sec: Math.round((Date.now() - info.mtimeMs) / 1000),
          phase: data?.phase ?? null,
          events: data?.events ?? null,
          started_at: data?.started_at ?? null,
          await_command: safeHash ? buildAwaitCommand(safeHash, cwd) : null,
        });
      } catch {
        continue;
      }
    }
  } catch (error) {
    if (error?.code !== "ENOENT") throw error;
  }

  const pendingEntries = [];
  const pendingDir = path.join(stateRoot, "pending");
  try {
    const entries = await readdir(pendingDir, { withFileTypes: true });
    for (const entry of entries) {
      if (!entry.isFile() || !entry.name.endsWith(".json")) continue;
      const fullPath = path.join(pendingDir, entry.name);
      try {
        const rawBytes = await readFile(fullPath);
        const specData = JSON.parse(rawBytes.toString("utf8"));
        const specHash = hashSpec(rawBytes);
        pendingEntries.push({
          file: entry.name,
          spec_hash: specHash,
          scene: specData?.scene ?? null,
          title: specData?.title ?? null,
          pending_path: fullPath,
          await_command: buildAwaitCommand(specHash, cwd),
        });
      } catch {
        continue;
      }
    }
  } catch (error) {
    if (error?.code !== "ENOENT") throw error;
  }

  const recentReceipts = [];
  const receiptsDir = path.join(stateRoot, "receipts");
  try {
    const entries = await readdir(receiptsDir, { withFileTypes: true });
    const fileStats = [];
    for (const entry of entries) {
      if (!entry.isFile() || !entry.name.endsWith(".json")) continue;
      const fullPath = path.join(receiptsDir, entry.name);
      try {
        const info = await stat(fullPath);
        fileStats.push({ fullPath, mtimeMs: info.mtimeMs, specHash: entry.name.slice(0, -5) });
      } catch {
        continue;
      }
    }
    fileStats.sort((a, b) => b.mtimeMs - a.mtimeMs);
    for (const item of fileStats.slice(0, 10)) {
      try {
        const receipt = JSON.parse(await readFile(item.fullPath, "utf8"));
        const hasReceiptHash = receipt?.spec_hash !== undefined && receipt?.spec_hash !== null;
        const rawReceiptHash = typeof receipt?.spec_hash === "string" && SAFE_SPEC_HASH_RE.test(receipt.spec_hash)
          ? receipt.spec_hash
          : null;
        const safeFallbackHash = !hasReceiptHash && SAFE_SPEC_HASH_RE.test(item.specHash)
          ? item.specHash
          : null;
        const safeHash = rawReceiptHash ?? safeFallbackHash;
        recentReceipts.push({
          spec_hash: safeHash,
          scene: receipt?.scene ?? null,
          error_class: receipt?.error_class ?? null,
          codex_session_id: receipt?.codex_session_id ?? null,
          lane_finished_at: receipt?.lane_finished_at ?? null,
          verdict: receipt?.verdict ?? null,
          model_used: receipt?.model_used ?? null,
          effort: receipt?.effort ?? null,
          finished_at: receipt?.finished_at ?? null,
          receipt_path: item.fullPath,
          await_command: safeHash ? buildAwaitCommand(safeHash, cwd) : null,
        });
      } catch {
        continue;
      }
    }
  } catch (error) {
    if (error?.code !== "ENOENT") throw error;
  }

  return {
    isError: false,
    data: {
      cwd,
      pending: pendingEntries,
      running: runningEntries,
      recent_receipts: recentReceipts,
      cooldown,
    },
  };
}

async function handleDoctorTool(args) {
  const cwd = path.resolve(args?.cwd ?? process.cwd());
  const codexHome = path.join(homedir(), ".codex");

  const [codexBin, gitBin, py3Bin, pluginVersion] = await Promise.all([
    probeBinary("codex", ["--version"]),
    probeBinary("git", ["--version"]),
    probeBinary("python3", ["--version"]),
    readPluginVersion(),
  ]);
  const pythonBin = py3Bin.available ? py3Bin : await probeBinary("py", ["--version"]);

  let routingProfile = { valid: false, error: null, codex_reuse_window_sec: null, scenes: {} };
  try {
    const parsed = parseRoutingProfile(await readFile(ROUTING_PROFILE_PATH, "utf8"));
    const scenesSummary = {};
    for (const scene of SCENES) {
      const cfg = parsed.scenes[scene];
      scenesSummary[scene] = {
        mode: cfg.mode,
        default: cfg.defaultPick?.dial ?? null,
        escalation: cfg.escalationDials,
      };
    }
    routingProfile = {
      valid: true,
      error: null,
      codex_reuse_window_sec: Math.round(parsed.codexReuseWindowMs / 1000),
      scenes: scenesSummary,
    };
  } catch (error) {
    routingProfile.error = errorMessage(error);
  }

  const sceneTemplates = {};
  await Promise.all(
    SCENES.map(async (scene) => {
      sceneTemplates[scene] = await exists(path.join(SCENES_DIR, `${scene}.md`));
    }),
  );

  const [codexAuthPresent, codexConfigPresent, cooldown] = await Promise.all([
    exists(path.join(codexHome, "auth.json")),
    exists(path.join(codexHome, "config.toml")),
    readCooldown("codex").catch(() => null),
  ]);

  return {
    isError: false,
    data: {
      ok: codexBin.available && routingProfile.valid && Object.values(sceneTemplates).every(Boolean),
      plugin_version: pluginVersion,
      cwd,
      binaries: {
        node: { available: true, version: process.version },
        codex: codexBin,
        git: gitBin,
        python: pythonBin,
      },
      routing_profile: routingProfile,
      scene_templates: sceneTemplates,
      codex_config: {
        auth_file_present: codexAuthPresent,
        config_file_present: codexConfigPresent,
      },
      cooldown,
    },
  };
}

function sendJsonRpc(message) {
  process.stdout.write(`${JSON.stringify(message)}\n`);
}

function sendResult(id, result) {
  sendJsonRpc({ jsonrpc: "2.0", id, result });
}

function sendError(id, code, message) {
  sendJsonRpc({ jsonrpc: "2.0", id, error: { code, message } });
}

async function dispatchRequest(message, pluginVersion, signal) {
  const { id, method, params } = message;
  const isNotification = id === undefined || id === null;

  if (method === "initialize") {
    const protocolVersion = typeof params?.protocolVersion === "string"
      ? params.protocolVersion
      : "2024-11-05";
    sendResult(id, {
      protocolVersion,
      capabilities: {
        tools: { listChanged: false },
      },
      serverInfo: {
        name: "codex",
        version: pluginVersion,
      },
    });
    return;
  }

  if (method === "notifications/initialized" || method === "notifications/cancelled") {
    return;
  }

  if (method === "ping") {
    if (!isNotification) sendResult(id, {});
    return;
  }

  if (method === "tools/list") {
    sendResult(id, { tools: TOOLS });
    return;
  }

  if (method === "tools/call") {
    const toolName = params?.name;
    const args = params?.arguments === undefined ? {} : params.arguments;
    let outcome;
    try {
      const definition = TOOLS.find((tool) => tool.name === toolName);
      if (definition) validateToolArguments(definition, args);
      switch (toolName) {
        case "advisor_dispatch":
          outcome = await handleDispatchTool(args, signal);
          break;
        case "advisor_review": {
          outcome = await handleDispatchTool(
            {
              ...args,
              verification: undefined,
              scene: "review",
              diff_ref: args?.base_ref,
            },
            signal,
          );
          break;
        }
        case "advisor_status":
          outcome = await handleStatusTool(args);
          break;
        case "advisor_doctor":
          outcome = await handleDoctorTool(args);
          break;
        default:
          sendError(id, -32602, `Unknown tool: ${toolName}`);
          return;
      }
    } catch (error) {
      outcome = {
        isError: true,
        data: { ok: false, error: errorMessage(error) },
      };
    }

    sendResult(id, {
      content: [{ type: "text", text: JSON.stringify(outcome.data, null, 2) }],
      isError: Boolean(outcome.isError),
    });
    return;
  }

  if (!isNotification) {
    sendError(id, -32601, `Method not found: ${method}`);
  }
}

async function runServer() {
  const pluginVersion = await readPluginVersion();
  const abortController = new AbortController();
  const inFlight = new Set();

  const rl = createInterface({
    input: process.stdin,
    crlfDelay: Infinity,
  });

  rl.on("line", (line) => {
    const trimmed = line.trim();
    if (!trimmed) return;
    let message;
    try {
      message = JSON.parse(trimmed);
    } catch {
      sendError(null, -32700, "Parse error");
      return;
    }
    const task = dispatchRequest(message, pluginVersion, abortController.signal).catch((error) => {
      runtime.diagnostic(`request error: ${errorMessage(error)}`);
      if (message?.id !== undefined && message?.id !== null) {
        sendError(message.id, -32603, errorMessage(error));
      }
    });
    inFlight.add(task);
    void task.finally(() => {
      inFlight.delete(task);
    });
  });

  await new Promise((resolve) => {
    rl.once("close", resolve);
  });
  abortController.abort();
  await Promise.allSettled([...inFlight]);
}

await runServer();
