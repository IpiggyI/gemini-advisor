// Run with native Windows Node: node tests/test_hooks_windows.cjs
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const assert = require('node:assert/strict');

if (process.platform !== 'win32') {
  console.log('SKIP native Windows hook tests: requires Windows Node');
  process.exit(0);
}

const repoRoot = path.resolve(__dirname, '..');
const srcPlugin = path.join(repoRoot, 'plugins', 'gemini-advisor');
const hooksJson = JSON.parse(fs.readFileSync(path.join(srcPlugin, 'hooks.json'), 'utf8'));
assert.deepEqual(Object.keys(hooksJson).sort(), ['judgment-reminder', 'receipt-reminder', 'session-start']);
assert(!JSON.stringify(hooksJson).includes('PreToolUse'));
const cmds = {
  sessionStart: hooksJson['session-start'].SessionStart[0].command,
  judgmentReminder: hooksJson['judgment-reminder'].PostInvocation[0].command,
  receiptReminder: hooksJson['receipt-reminder'].Stop[0].command,
};

// Copy plugin to a local Windows temp path containing spaces and parentheses to
// exercise cmd.exe quoting and avoid UNC working-directory fallback.
const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'gemini advisor (hooks) '));
const pluginDir = path.join(tmpRoot, 'gemini-advisor');
const workDir = path.join(tmpRoot, '工作区');
const homeDir = path.join(tmpRoot, 'home');

function copyTree(src, dst) {
  fs.mkdirSync(dst, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    if (entry.name === '__pycache__') continue;
    const from = path.join(src, entry.name);
    const to = path.join(dst, entry.name);
    if (entry.isDirectory()) copyTree(from, to);
    else fs.copyFileSync(from, to);
  }
}

function escapeGoWinArg(arg) {
  if (!/[ \t"]/.test(arg)) return arg;
  let out = '"';
  let slashes = 0;
  for (const ch of arg) {
    if (ch === '\\') slashes += 1;
    else if (ch === '"') {
      out += '\\'.repeat(slashes * 2 + 1) + '"';
      slashes = 0;
    } else {
      out += '\\'.repeat(slashes) + ch;
      slashes = 0;
    }
  }
  out += '\\'.repeat(slashes * 2) + '"';
  return out;
}

function runGoCmdHook(command, payload, extraEnv = {}) {
  const env = {
    ...process.env,
    HOME: homeDir,
    USERPROFILE: homeDir,
    PLUGIN_ROOT: pluginDir,
    ...extraEnv,
  };
  if ('PATH' in extraEnv) {
    for (const key of Object.keys(env)) {
      if (key.toLowerCase() === 'path' && key !== 'PATH') delete env[key];
    }
  }
  const input = Buffer.from(JSON.stringify(payload, null, 2), 'utf8');
  return spawnSync('cmd.exe', ['/c', escapeGoWinArg(command)], {
    cwd: pluginDir,
    env,
    input,
    windowsVerbatimArguments: true,
  });
}

function parseOut(result) {
  return {
    status: result.status,
    stdout: result.stdout.toString('utf8'),
    stderr: result.stderr.toString('utf8'),
  };
}

try {
  copyTree(srcPlugin, pluginDir);
  fs.mkdirSync(path.join(pluginDir, 'skills', 'orchestration'), { recursive: true });
  fs.writeFileSync(
    path.join(pluginDir, 'skills', 'orchestration', 'delegation-card.md'),
    'Fixture Card: `node {plugin_root}/scripts/dispatch.mjs`\n',
    'utf8',
  );
  fs.mkdirSync(path.join(workDir, '.gemini-advisor', 'pending'), { recursive: true });
  fs.mkdirSync(path.join(workDir, '.gemini-advisor', 'running'), { recursive: true });
  fs.mkdirSync(path.join(workDir, '.gemini-advisor', 'receipts'), { recursive: true });
  fs.mkdirSync(path.join(homeDir, '.gemini-advisor', 'reminded'), { recursive: true });

  const oldMs = Date.now() - 31 * 86400 * 1000;
  const oldSec = new Date(oldMs);
  const oldRunning = path.join(workDir, '.gemini-advisor', 'running', 'old.json');
  const oldReceipt = path.join(workDir, '.gemini-advisor', 'receipts', 'old.json');
  const oldMarker = path.join(homeDir, '.gemini-advisor', 'reminded', 'old-marker');
  const freshMarker = path.join(homeDir, '.gemini-advisor', 'reminded', 'fresh-marker');
  for (const file of [oldRunning, oldReceipt, oldMarker, freshMarker]) {
    fs.writeFileSync(file, '{}', 'utf8');
  }
  for (const file of [oldRunning, oldReceipt, oldMarker]) {
    fs.utimesSync(file, oldSec, oldSec);
  }

  // 1. SessionStart injects card, expands {plugin_root}, and prunes 30d workspace + home reminded/
  const rStart = parseOut(runGoCmdHook(cmds.sessionStart, {
    hookEventName: 'SessionStart',
    conversationId: 'win-conv-1',
    rootConversationId: 'win-conv-1',
    cwd: workDir,
    lastUserInput: '中文测试',
  }));
  assert.equal(rStart.status, 0, rStart.stderr);
  assert.equal(rStart.stderr, '', rStart.stderr);
  const startJson = JSON.parse(rStart.stdout);
  assert(startJson.injectSteps[0].systemMessage.systemMessage.includes(pluginDir), rStart.stdout);
  assert.equal(fs.existsSync(oldRunning), false);
  assert.equal(fs.existsSync(oldReceipt), false);
  assert.equal(fs.existsSync(oldMarker), false);
  assert.equal(fs.existsSync(freshMarker), true);
  console.log('PASS 1: Windows cmd /c session-start inject + 30d workspace/reminded cleanup');

  // 2. PostInvocation judgment-reminder fires once per self/missing write and never blocks
  const transcriptPath = path.join(tmpRoot, 'transcript_full.jsonl');
  const session = {
    conversationId: 'win-conv-1',
    rootConversationId: 'win-conv-1',
    cwd: workDir,
    workspacePaths: [workDir],
    transcriptPath,
  };
  const targetFile = path.join(workDir, 'src', 'app.js');
  const rows = [
    {
      step_index: 0,
      type: 'PLANNER_RESPONSE',
      content: 'Unit: app who=self basis=win-test',
      tool_calls: [{ name: 'write_file', args: { Path: targetFile } }],
    },
    {
      step_index: 1,
      type: 'GENERIC',
      status: 'DONE',
      content: 'Wrote file.',
    },
  ];
  fs.writeFileSync(transcriptPath, rows.map(r => JSON.stringify(r)).join('\n') + '\n', 'utf8');
  const rJudge1 = parseOut(runGoCmdHook(cmds.judgmentReminder, {
    ...session,
    hookEventName: 'PostInvocation',
    initialNumSteps: 0,
  }));
  assert.equal(rJudge1.status, 0, rJudge1.stderr);
  assert.equal(rJudge1.stderr, '', rJudge1.stderr);
  const j1 = JSON.parse(rJudge1.stdout);
  assert.match(j1.injectSteps[0].systemMessage.systemMessage, /gemini-advisor judgment reminder:/);
  assert.equal(j1.terminationBehavior, '');

  const rJudge2 = parseOut(runGoCmdHook(cmds.judgmentReminder, {
    ...session,
    hookEventName: 'PostInvocation',
    initialNumSteps: 0,
  }));
  assert.equal(rJudge2.status, 0, rJudge2.stderr);
  assert.deepEqual(JSON.parse(rJudge2.stdout), {});
  console.log('PASS 2: Windows cmd /c PostInvocation judgment-reminder one-time inject');

  // 3. Stop receipt-reminder emits continue once, then allow on continuationActive and repeat
  fs.writeFileSync(
    path.join(workDir, '.gemini-advisor', 'pending', 'win-job.json'),
    JSON.stringify({ task: 'win-test' }),
    'utf8',
  );
  const rStopCont = parseOut(runGoCmdHook(cmds.receiptReminder, {
    ...session,
    hookEventName: 'Stop',
    terminationReason: 'NO_TOOL_CALL',
    continuationActive: true,
    lastUserInput: '在中文区域 Windows 下检验收尾提醒',
  }));
  assert.equal(rStopCont.status, 0, rStopCont.stderr);
  assert.deepEqual(JSON.parse(rStopCont.stdout), { decision: 'allow' });

  const rStop1 = parseOut(runGoCmdHook(cmds.receiptReminder, {
    ...session,
    hookEventName: 'Stop',
    terminationReason: 'NO_TOOL_CALL',
    lastUserInput: '在中文区域 Windows 下检验收尾提醒',
  }));
  assert.equal(rStop1.status, 0, rStop1.stderr);
  assert.equal(rStop1.stderr, '', rStop1.stderr);
  const s1 = JSON.parse(rStop1.stdout);
  assert.equal(s1.decision, 'continue', rStop1.stdout);
  assert.match(s1.reason, /gemini-advisor receipt reminder:/);
  assert.match(s1.reason, /win-job\.json/);

  const rStop2 = parseOut(runGoCmdHook(cmds.receiptReminder, {
    ...session,
    hookEventName: 'Stop',
    terminationReason: 'NO_TOOL_CALL',
  }));
  assert.equal(rStop2.status, 0, rStop2.stderr);
  assert.deepEqual(JSON.parse(rStop2.stdout), { decision: 'allow' });
  console.log('PASS 3: Windows cmd /c Stop receipt-reminder continue once then allow');

  // 4. Independent home reminded/ cleanup works even when workspace lacks .gemini-advisor/
  const bareWorkDir = path.join(tmpRoot, '空目录 (中文)');
  fs.mkdirSync(bareWorkDir, { recursive: true });
  const oldMarker2 = path.join(homeDir, '.gemini-advisor', 'reminded', 'old-marker-2');
  fs.writeFileSync(oldMarker2, '{}', 'utf8');
  fs.utimesSync(oldMarker2, oldSec, oldSec);
  const rStartBare = parseOut(runGoCmdHook(cmds.sessionStart, {
    hookEventName: 'SessionStart',
    conversationId: 'win-conv-2',
    rootConversationId: 'win-conv-2',
    cwd: bareWorkDir,
  }));
  assert.equal(rStartBare.status, 0, rStartBare.stderr);
  assert.equal(fs.existsSync(oldMarker2), false);
  console.log('PASS 4: Windows cmd /c independent home reminded/ cleanup');

  // 5. Fail-open when PATH has no Python runtime
  const noPyEnv = { PATH: 'C:\\Windows\\System32' };
  const rNoPyStart = parseOut(runGoCmdHook(cmds.sessionStart, { hookEventName: 'SessionStart' }, noPyEnv));
  assert.equal(rNoPyStart.status, 0, rNoPyStart.stderr);
  assert.deepEqual(JSON.parse(rNoPyStart.stdout), {});
  assert.match(rNoPyStart.stderr, /session-start skipped: python runtime missing/);

  const rNoPyJudge = parseOut(runGoCmdHook(cmds.judgmentReminder, { hookEventName: 'PostInvocation' }, noPyEnv));
  assert.equal(rNoPyJudge.status, 0, rNoPyJudge.stderr);
  assert.deepEqual(JSON.parse(rNoPyJudge.stdout), {});
  assert.match(rNoPyJudge.stderr, /judgment-reminder skipped: python runtime missing/);

  const rNoPyStop = parseOut(runGoCmdHook(cmds.receiptReminder, { hookEventName: 'Stop' }, noPyEnv));
  assert.equal(rNoPyStop.status, 0, rNoPyStop.stderr);
  assert.deepEqual(JSON.parse(rNoPyStop.stdout), { decision: 'allow' });
  assert.match(rNoPyStop.stderr, /receipt-reminder skipped: python runtime missing/);
  console.log('PASS 5: Windows cmd /c fail-open without Python');

  assert.equal(fs.existsSync(path.join(pluginDir, 'NUL')), false, 'stray NUL file created');
  assert.equal(fs.existsSync(path.join(homeDir, '.gemini-advisor', 'telemetry.jsonl')), false);
  console.log('PASS 6: No stray NUL or telemetry files');
} finally {
  fs.rmSync(tmpRoot, { recursive: true, force: true });
}
