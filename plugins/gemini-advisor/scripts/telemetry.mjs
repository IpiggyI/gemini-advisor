import { mkdir, open, readFile } from "node:fs/promises";
import { homedir } from "node:os";
import path from "node:path";

export const LINE_LIMIT = 4096;
const LIST_FIELDS = ["changed_files", "blocked_specs", "contracts", "wide_checks"];

async function pluginVersion() {
  try {
    const manifest = new URL("../plugin.json", import.meta.url);
    const { version } = JSON.parse(await readFile(manifest, "utf8"));
    return typeof version === "string" ? version : null;
  } catch {
    return null;
  }
}

export function encodeLine(rawRecord) {
  const record = { ...rawRecord };
  const encode = () => Buffer.from(`${JSON.stringify(record)}\n`, "utf8");
  let line = encode();
  if (line.length <= LINE_LIMIT) return line;

  record.truncated = [];
  const strings = Object.keys(record)
    .filter((key) => typeof record[key] === "string" && !["event", "ts", "reason", "note"].includes(key))
    .sort((a, b) => record[b].length - record[a].length);
  for (const key of [...LIST_FIELDS, "reason", "note", ...strings]) {
    if (!record[key]?.length) continue;
    const isString = typeof record[key] === "string";
    const value = isString ? Array.from(record[key]) : record[key];
    const prefix = (length) => (isString ? value.slice(0, length).join("") : value.slice(0, length));
    record.truncated.push(key);
    let low = 0;
    let high = value.length - 1;
    while (low <= high) {
      const middle = Math.floor((low + high) / 2);
      record[key] = prefix(middle);
      if (encode().length <= LINE_LIMIT) low = middle + 1;
      else high = middle - 1;
    }
    record[key] = prefix(Math.max(high, 0));
    line = encode();
    if (line.length <= LINE_LIMIT) return line;
  }
  throw new RangeError("telemetry line exceeds byte limit");
}

export async function appendEvent(event, fields = {}) {
  const mainSessionId = fields.main_session_id ?? process.env.ANTIGRAVITY_CONVERSATION_ID ?? null;
  const line = encodeLine({
    v: 1,
    event,
    ts: new Date().toISOString(),
    plugin_version: await pluginVersion(),
    ...fields,
    main_session_id: mainSessionId,
  });
  const directory = path.join(homedir(), ".gemini-advisor");
  await mkdir(directory, { recursive: true });
  const file = await open(path.join(directory, "telemetry.jsonl"), "a", 0o600);
  try {
    const { bytesWritten } = await file.write(line);
    if (bytesWritten !== line.length) throw new Error("incomplete telemetry write");
  } finally {
    await file.close();
  }
}
