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
const cmds = {
  sessionStart: hooksJson['session-start'].SessionStart[0].command,
  planGate: hooksJson['plan-gate'].PreToolUse[0].hooks[0].command,
  editGate: hooksJson['edit-gate'].PreToolUse[0].hooks[0].command,
  commandGate: hooksJson['command-gate'].PreToolUse[0].hooks[0].command,
  receiptGate: hooksJson['receipt-gate'].Stop[0].command,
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
  const input = Buffer.from(JSON.stringify(payload), 'utf8');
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
  fs.mkdirSync(homeDir, { recursive: true });
  fs.writeFileSync(
    path.join(workDir, '.gemini-advisor', 'pending', 'win-job.json'),
    JSON.stringify({ task: 'win-test' }),
  );
  const transcriptPath = path.join(tmpRoot, 'transcript_full.jsonl');
  fs.writeFileSync(
    transcriptPath,
    JSON.stringify({ type: 'USER_INPUT', source: 'USER_EXPLICIT', step_index: 0, content: 'edit windows' }) + '\n',
    'utf8',
  );

  // 1. SessionStart injects card and expands {plugin_root}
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
  console.log('PASS 1: Windows cmd /c session-start inject + {plugin_root}');

  // 2. Plan gate deny + allow
  const rPlanDeny = parseOut(runGoCmdHook(cmds.planGate, {
    hookEventName: 'PreToolUse',
    conversationId: 'win-conv-1',
    rootConversationId: 'win-conv-1',
    cwd: workDir,
    toolCall: { name: 'exit_plan_mode', args: { plan: 'Unit: api who=codex basis=no-scene' } },
  }));
  assert.equal(JSON.parse(rPlanDeny.stdout).decision, 'deny');
  const rPlanAllow = parseOut(runGoCmdHook(cmds.planGate, {
    hookEventName: 'PreToolUse',
    conversationId: 'win-conv-1',
    rootConversationId: 'win-conv-1',
    cwd: workDir,
    toolCall: { name: 'exit_plan_mode', args: { plan: 'Unit: api who=codex scene=work basis=win-test' } },
  }));
  assert.equal(JSON.parse(rPlanAllow.stdout).decision, 'allow');
  console.log('PASS 2: Windows cmd /c plan-gate deny + allow');

  // 3. Edit gate deny once + allow_after_deny
  const targetFile = path.join(workDir, 'src', 'app.js');
  const editPayload = {
    hookEventName: 'PreToolUse',
    conversationId: 'win-edit-1',
    rootConversationId: 'win-edit-1',
    cwd: workDir,
    workspacePaths: [workDir],
    transcriptPath,
    toolCall: { name: 'write_file', args: { Path: targetFile } },
  };
  const rEditDeny = parseOut(runGoCmdHook(cmds.editGate, editPayload));
  assert.equal(JSON.parse(rEditDeny.stdout).decision, 'deny');
  const rEditAllow = parseOut(runGoCmdHook(cmds.editGate, editPayload));
  assert.equal(JSON.parse(rEditAllow.stdout).decision, 'allow');
  console.log('PASS 3: Windows cmd /c edit-gate deny-once + allow_after_deny');

  // 4. Command gate MCP passthrough + polling deny
  const rMcp = parseOut(runGoCmdHook(cmds.commandGate, {
    hookEventName: 'PreToolUse',
    conversationId: 'win-mcp-1',
    cwd: workDir,
    toolCall: {
      name: 'call_mcp_tool',
      args: { ServerName: 'gemini-advisor_codex', ToolName: 'advisor_dispatch', Arguments: { scene: 'work' } },
    },
  }));
  assert.equal(rMcp.status, 0, rMcp.stderr);
  assert.deepEqual(JSON.parse(rMcp.stdout), { decision: 'allow' });
  const rPoll = parseOut(runGoCmdHook(cmds.commandGate, {
    hookEventName: 'PreToolUse',
    conversationId: 'win-mcp-1',
    cwd: workDir,
    toolCall: { name: 'run_command', args: { CommandLine: 'node.exe C:\\p\\scripts\\run-codex.mjs --spec a & sleep 3' } },
  }));
  assert.equal(JSON.parse(rPoll.stdout).decision, 'deny');
  console.log('PASS 4: Windows cmd /c command-gate MCP passthrough + poll deny');

  // 5. Stop receipt-gate blocks with Chinese cwd and Chinese lastUserInput
  const rStop = parseOut(runGoCmdHook(cmds.receiptGate, {
    hookEventName: 'Stop',
    cwd: workDir,
    terminationReason: 'NO_TOOL_CALL',
    lastUserInput: '在中文区域 Windows 下检验回执门禁',
  }));
  assert.equal(rStop.status, 0, rStop.stderr);
  assert.equal(rStop.stderr, '', rStop.stderr);
  const stopJson = JSON.parse(rStop.stdout);
  assert.equal(stopJson.decision, 'continue', rStop.stdout);
  assert(stopJson.reason.includes('win-job.json'), stopJson.reason);
  assert(stopJson.reason.includes(pluginDir), stopJson.reason);
  console.log('PASS 5: Windows cmd /c receipt-gate continue (UTF-8 cwd + expanded path)');

  // 6. Fail-open when PATH has no Python runtime
  const rNoPyStart = parseOut(runGoCmdHook(cmds.sessionStart, {
    hookEventName: 'SessionStart',
    conversationId: 'win-conv-1',
  }, { PATH: 'C:\\Windows\\System32' }));
  assert.equal(rNoPyStart.status, 0, rNoPyStart.stderr);
  assert.deepEqual(JSON.parse(rNoPyStart.stdout), {});

  const rNoPyGate = parseOut(runGoCmdHook(cmds.planGate, {
    hookEventName: 'PreToolUse',
    toolCall: { name: 'exit_plan_mode', args: { plan: '' } },
  }, { PATH: 'C:\\Windows\\System32' }));
  assert.equal(rNoPyGate.status, 0, rNoPyGate.stderr);
  assert.deepEqual(JSON.parse(rNoPyGate.stdout), { decision: 'allow' });
  assert(rNoPyGate.stderr.includes('plan gate skipped: python runtime missing'), rNoPyGate.stderr);
  console.log('PASS 6: Windows cmd /c fail-open without Python');

  assert.equal(fs.existsSync(path.join(homeDir, '.gemini-advisor', 'telemetry.jsonl')), false);
  assert.equal(fs.existsSync(path.join(pluginDir, 'NUL')), false, 'stray NUL file created');
} finally {
  fs.rmSync(tmpRoot, { recursive: true, force: true });
}
