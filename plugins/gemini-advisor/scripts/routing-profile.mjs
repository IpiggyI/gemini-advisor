#!/usr/bin/env node

import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const SCENES = ["plan", "check", "work", "review"];
const VALID_MODES = new Set(["report", "implement"]);
const HEADER = "| Scene | Mode | Default | Escalation |";
const TIME_UNITS_MS = new Map([
  ["second", 1_000],
  ["seconds", 1_000],
  ["sec", 1_000],
  ["minute", 60_000],
  ["minutes", 60_000],
  ["min", 60_000],
  ["hour", 3_600_000],
  ["hours", 3_600_000],
  ["hr", 3_600_000],
]);

function parseCandidate(rawCandidate) {
  const match = /^([\w.-]+)(?:\[([\w*, ]+)\])?$/.exec(rawCandidate.trim());
  if (!match) throw new Error(`invalid candidate: ${rawCandidate}`);
  const model = match[1];
  if (match[2] === undefined) {
    return { dials: [model], defaultPick: { model, effort: null, dial: model } };
  }
  const items = match[2].split(",").map((s) => s.trim());
  if (items.length === 0 || items.some((item) => item === "")) {
    throw new Error(`empty effort entry in: ${rawCandidate}`);
  }
  const dials = [];
  let starredEffort = null;
  let firstEffort = null;
  for (const raw of items) {
    if (!/^\w+\*?$/.test(raw)) throw new Error(`invalid effort: ${raw}`);
    const clean = raw.replace("*", "");
    if (firstEffort === null) firstEffort = clean;
    if (raw.endsWith("*")) {
      if (starredEffort !== null) throw new Error(`multiple '*' in: ${rawCandidate}`);
      starredEffort = clean;
    }
    dials.push(`${model}[${clean}]`);
  }
  const pickedEffort = starredEffort ?? firstEffort;
  return {
    dials,
    defaultPick: { model, effort: pickedEffort, dial: `${model}[${pickedEffort}]` },
  };
}

function parseCell(cell) {
  const trimmed = cell.trim();
  if (!trimmed || trimmed === "—") {
    return { dials: [], defaultPick: null };
  }
  const dials = new Set();
  const modelDefaults = {};
  let defaultPick = null;
  for (const candidate of trimmed.split(" › ")) {
    const parsed = parseCandidate(candidate);
    if (defaultPick === null) defaultPick = parsed.defaultPick;
    if (!(parsed.defaultPick.model in modelDefaults)) {
      modelDefaults[parsed.defaultPick.model] = parsed.defaultPick.effort;
    }
    for (const dial of parsed.dials) dials.add(dial);
  }
  return { dials: [...dials].sort(), defaultPick, modelDefaults };
}

function parseSceneTable(lines, start) {
  if (!/^\|\s*:?-+:?\s*\|\s*:?-+:?\s*\|\s*:?-+:?\s*\|\s*:?-+:?\s*\|$/.test(lines[start + 1] ?? "")) {
    throw new Error("missing Codex scenes table separator");
  }
  const scenes = {};
  for (let index = start + 2; lines[index]?.startsWith("|"); index += 1) {
    const cells = lines[index].split("|").slice(1, -1).map((cell) => cell.trim());
    const [scene, mode, defCell, escCell] = cells;
    if (cells.length !== 4 || !SCENES.includes(scene) || scenes[scene]) {
      throw new Error(`invalid or duplicate scene row: ${lines[index]}`);
    }
    if (!VALID_MODES.has(mode)) {
      throw new Error(`invalid mode ${mode} for scene ${scene}`);
    }
    const defParsed = parseCell(defCell);
    const escParsed = parseCell(escCell);
    if (defParsed.dials.length === 0 || !defParsed.defaultPick) {
      throw new Error(`scene ${scene} must declare at least one Default dial`);
    }
    scenes[scene] = {
      mode,
      defaultDials: defParsed.dials,
      defaultPick: defParsed.defaultPick,
      defaultModelEfforts: defParsed.modelDefaults,
      escalationDials: escParsed.dials,
      escalationPick: escParsed.defaultPick,
      escalationModelEfforts: escParsed.modelDefaults,
    };
  }
  if (SCENES.some((scene) => !scenes[scene])) {
    throw new Error("missing scene row in Codex scenes table");
  }
  return scenes;
}

export function parseCodexReuseWindow(markdown) {
  const lines = markdown.split(/\r?\n/).map((line) => line.trim());
  let inSection = false;
  for (const line of lines) {
    if (line === "## Session reuse windows") {
      inSection = true;
      continue;
    }
    if (line.startsWith("## ")) {
      inSection = false;
      continue;
    }
    if (!inSection) continue;
    const match = /^-\s*codex lane(?:\s*(?:\([^)]*\)|（[^）]*）))?\s*[:：]\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]+)\b/i.exec(line);
    if (!match) continue;
    const amount = Number(match[1]);
    const unitMs = TIME_UNITS_MS.get(match[2].toLowerCase());
    if (!Number.isFinite(amount) || amount <= 0 || !unitMs) {
      throw new Error(`invalid codex reuse window: ${line}`);
    }
    return amount * unitMs;
  }
  throw new Error("missing codex lane entry under ## Session reuse windows");
}

export function parseRoutingProfile(markdown) {
  if (typeof markdown !== "string") {
    throw new Error("routing profile must be a string");
  }
  const lines = markdown.split(/\r?\n/).map((line) => line.trim());
  let scenes = null;
  let inScenesSection = false;
  for (let index = 0; index < lines.length; index += 1) {
    if (lines[index] === "## Codex scenes") {
      inScenesSection = true;
      continue;
    }
    if (lines[index].startsWith("## ")) {
      inScenesSection = false;
      continue;
    }
    if (lines[index] !== HEADER) continue;
    if (!inScenesSection || scenes !== null) {
      throw new Error("unexpected or duplicate Codex scenes table");
    }
    scenes = parseSceneTable(lines, index);
  }
  if (scenes === null) {
    throw new Error("missing ## Codex scenes table");
  }
  const codexReuseWindowMs = parseCodexReuseWindow(markdown);
  return { scenes, codexReuseWindowMs };
}

export function validateSceneSpec({ scene, mode, model, effort, escalateReason }, profile) {
  const fail = (message) => ({
    valid: false,
    escalated: false,
    effectiveMode: null,
    effectiveModel: null,
    effectiveEffort: null,
    message,
  });

  if (!SCENES.includes(scene)) {
    return fail(`scene must be one of: ${SCENES.join(", ")}`);
  }
  const entry = profile?.scenes?.[scene];
  if (!entry) {
    return fail(`routing profile is missing scene ${scene}`);
  }
  if (mode !== undefined && mode !== entry.mode) {
    return fail(`scene ${scene} requires mode ${entry.mode} (got ${mode})`);
  }

  let effectiveModel = model;
  let effectiveEffort = effort;
  if (effectiveModel === undefined && effectiveEffort === undefined) {
    effectiveModel = entry.defaultPick.model;
    effectiveEffort = entry.defaultPick.effort;
  } else if (effectiveModel === undefined && effectiveEffort !== undefined) {
    const matchInDefault = entry.defaultDials.find((d) => d.endsWith(`[${effectiveEffort}]`));
    if (matchInDefault) {
      effectiveModel = matchInDefault.slice(0, matchInDefault.indexOf("["));
    } else {
      const matchInEsc = entry.escalationDials.find((d) => d.endsWith(`[${effectiveEffort}]`));
      effectiveModel = matchInEsc
        ? matchInEsc.slice(0, matchInEsc.indexOf("["))
        : entry.defaultPick.model;
    }
  } else if (effectiveModel !== undefined && effectiveEffort === undefined) {
    if (entry.defaultModelEfforts && effectiveModel in entry.defaultModelEfforts) {
      effectiveEffort = entry.defaultModelEfforts[effectiveModel];
    } else if (entry.escalationModelEfforts && effectiveModel in entry.escalationModelEfforts) {
      effectiveEffort = entry.escalationModelEfforts[effectiveModel];
    } else {
      const firstDef = entry.defaultDials.find((d) => d.startsWith(`${effectiveModel}[`));
      if (firstDef) {
        effectiveEffort = firstDef.slice(firstDef.indexOf("[") + 1, -1);
      } else {
        const firstEsc = entry.escalationDials.find((d) => d.startsWith(`${effectiveModel}[`));
        if (firstEsc) {
          effectiveEffort = firstEsc.slice(firstEsc.indexOf("[") + 1, -1);
        }
      }
    }
  }

  const dial = effectiveEffort ? `${effectiveModel}[${effectiveEffort}]` : effectiveModel;
  const legalList = `default: ${entry.defaultDials.join(", ")}${
    entry.escalationDials.length ? `; escalation (with escalate_reason): ${entry.escalationDials.join(", ")}` : ""
  }`;

  if (entry.defaultDials.includes(dial)) {
    return {
      valid: true,
      escalated: false,
      effectiveMode: entry.mode,
      effectiveModel,
      effectiveEffort,
      message: null,
    };
  }
  if (entry.escalationDials.includes(dial)) {
    if (typeof escalateReason !== "string" || escalateReason.trim() === "") {
      return {
        valid: false,
        escalated: true,
        effectiveMode: entry.mode,
        effectiveModel,
        effectiveEffort,
        message: `dial ${dial} on scene ${scene} is an escalation and requires a non-empty escalate_reason; use ${entry.defaultPick.dial} by default or provide escalate_reason`,
      };
    }
    return {
      valid: true,
      escalated: true,
      effectiveMode: entry.mode,
      effectiveModel,
      effectiveEffort,
      message: null,
    };
  }

  return fail(`dial ${dial} is not allowed on scene ${scene}; ${legalList}`);
}

export function resolveSceneDial(scene, model, effort, escalateReason, profile) {
  return validateSceneSpec({ scene, model, effort, escalateReason }, profile);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const profilePath = process.argv[3];
  try {
    if (process.argv[2] !== "--dump" || !profilePath || process.argv.length !== 4) {
      throw new Error("usage: routing-profile.mjs --dump <profile-path>");
    }
    const parsed = parseRoutingProfile(await readFile(profilePath, "utf8"));
    process.stdout.write(`${JSON.stringify(parsed)}\n`);
  } catch (error) {
    process.stderr.write(`routing profile ${profilePath ?? ""}: ${error.message}\n`);
    process.exitCode = 1;
  }
}
