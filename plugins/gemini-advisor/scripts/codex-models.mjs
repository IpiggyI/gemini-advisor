// GPT series rules. This module imports nothing, so another repository can carry an identical copy.

// The series a caller may name instead of a full model id.
export const GPT_SERIES = ["luna", "sol", "astra"];
const DEFAULT_EFFORTS = { luna: "xhigh", sol: "high", astra: "medium", terra: "high" };
const FULL_ID = /^gpt-(\d+(?:\.\d+)*)-(luna|sol|astra|terra)$/;

export function isSeries(name) {
  return GPT_SERIES.includes(name);
}

// Returns { version: number[], series } for a full id such as gpt-6.3-sol, otherwise null.
export function parseModel(id) {
  const match = FULL_ID.exec(id);
  return match && { version: match[1].split(".").map(Number), series: match[2] };
}

// Accepts a series name or a full id; null for any other name.
export function defaultEffort(model) {
  const series = isSeries(model) ? model : parseModel(model)?.series;
  return series ? DEFAULT_EFFORTS[series] : null;
}

function compareVersions(left, right) {
  for (let index = 0; index < Math.max(left.length, right.length); index += 1) {
    const difference = (left[index] ?? 0) - (right[index] ?? 0);
    if (difference !== 0) return difference;
  }
  return 0;
}

function taggedError(message, causeCode) {
  const error = new Error(message);
  error.causeCode = causeCode;
  return error;
}

// Picks the newest visible model of a series from the object `codex debug models` prints and returns its full id.
// Throws an Error that names the available models or efforts when the series or the effort has no match.
export function resolveSeries(catalog, series, effort) {
  if (!Array.isArray(catalog?.models)) throw taggedError("The Codex model catalog has no models list.", "catalog_unreadable");
  const visible = catalog.models.filter((model) => model?.visibility === "list" && typeof model.slug === "string");
  const [newest] = visible
    .map((model) => ({ model, parsed: parseModel(model.slug) }))
    .filter(({ parsed }) => parsed?.series === series)
    .sort((left, right) => compareVersions(right.parsed.version, left.parsed.version));
  if (!newest) {
    throw taggedError(`Codex lists no model of the ${series} series. Available models: ${visible.map(({ slug }) => slug).join(", ") || "none"}.`, "no_series_match");
  }
  const { slug, supported_reasoning_levels: levels } = newest.model;
  const efforts = (Array.isArray(levels) ? levels : []).map((level) => level?.effort).filter((name) => typeof name === "string");
  if (!efforts.includes(effort)) {
    throw taggedError(`${slug} does not support effort ${effort}. Supported efforts: ${efforts.join(", ") || "none listed"}.`, "unsupported_effort");
  }
  return slug;
}
