// Run with native Windows Node: node tests/test_hooks_windows.cjs
const { pathToFileURL } = require('node:url');
const { createHash } = require('node:crypto');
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
assert(!JSON.stringify(hooksJson).includes('read-gate'));
const matcher = new RegExp(hooksJson['command-gate'].PreToolUse[0].matcher);
assert(matcher.test('run_command') && matcher.test('call_mcp_tool'));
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
  fs.mkdirSync(homeDir, { recursive: true });
  fs.writeFileSync(
    path.join(workDir, '.gemini-advisor', 'pending', 'win-job.json'),
    JSON.stringify({ task: 'win-test' }),
  );
  const transcriptPath = path.join(tmpRoot, 'transcript_full.jsonl');
  const session = {
    conversationId: 'win-conv-1', rootConversationId: 'win-conv-1',
    cwd: workDir, workspacePaths: [workDir], transcriptPath,
  };
  function append(step_index, row) {
    fs.appendFileSync(transcriptPath, JSON.stringify({ ...row, step_index, created_at: new Date().toISOString() }) + '\n');
  }
  function preTool(command, name, args) {
    const result = parseOut(runGoCmdHook(command, {
      ...session, hookEventName: 'PreToolUse', toolCall: { id: 'win-tool', name, args },
    }));
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stderr, '');
    return JSON.parse(result.stdout);
  }
  append(0, { type: 'USER_INPUT', source: 'USER_EXPLICIT', content: 'edit windows' });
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

  const plan = 'Unit: app who=self basis=win-test';
  append(1, { type: 'PLANNER_RESPONSE', content: `Plan-ID: P1\n${plan}` });
  const propose = () => preTool(cmds.planGate, 'exit_plan_mode', { plan });
  assert.equal(propose().decision, 'deny');
  const targetFile = path.join(workDir, 'src', 'app.js');
  const edit = () => preTool(cmds.editGate, 'write_file', { Path: targetFile });
  assert.equal(edit().decision, 'deny');
  assert.equal(edit().decision, 'deny');
  append(2, { type: 'USER_INPUT', source: 'USER_EXPLICIT', content: '批准 P1' });
  assert.equal(propose().decision, 'allow');
  assert.equal(preTool(cmds.planGate, 'exit_plan_mode', { plan: 'Unit: api who=codex basis=no-scene' }).decision, 'deny');
  console.log('PASS 2: Windows cmd /c plan-gate approval and format');
  assert.equal(edit().decision, 'allow');
  console.log('PASS 3: Windows cmd /c edit-gate retry denied until approval');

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
    ...session, hookEventName: 'Stop',
    cwd: workDir,
    terminationReason: 'NO_TOOL_CALL',
    lastUserInput: '在中文区域 Windows 下检验回执门禁',
  }));
  assert.equal(rStop.status, 0, rStop.stderr);
  assert.equal(rStop.stderr, '', rStop.stderr);
  const stopJson = JSON.parse(rStop.stdout);
  assert.equal(stopJson.decision, 'continue', rStop.stdout);
  assert.match(stopJson.reason, /pending contracts/);
  fs.unlinkSync(path.join(workDir, '.gemini-advisor', 'pending', 'win-job.json'));
  console.log('PASS 5: Windows cmd /c receipt-gate continue (UTF-8 cwd)');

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
  const noPyCommand = parseOut(runGoCmdHook(cmds.commandGate, {
    toolCall: { name: 'run_command', args: { CommandLine: 'git commit' } },
  }, { PATH: 'C:\\Windows\\System32', TEMP: tmpRoot }));
  assert.equal(noPyCommand.status, 0);
  assert.match(noPyCommand.stderr, /command gate skipped: python runtime missing/);
  assert.deepEqual(JSON.parse(noPyCommand.stdout), { decision: 'allow' });
  console.log('PASS 6: Windows cmd /c fail-open without Python');

  fs.mkdirSync(path.dirname(targetFile));
  fs.writeFileSync(targetFile, '中文');
  append(3, { type: 'PLANNER_RESPONSE', tool_calls: [{ name: 'write_file', args: { Path: targetFile } }] });
  const commit = preTool(cmds.commandGate, 'run_command', { CommandLine: 'git commit -m test' });
  assert.equal(commit.decision, 'deny');
  assert.match(commit.reason, /src\/app.js/);
  console.log('PASS 7: Windows cmd /c uncovered commit denied');

  const longText = '中文 %PATH% & | ^ ! < >\n'.repeat(1200);
  const fast = parseOut(runGoCmdHook(cmds.commandGate, {
    toolCall: { name: 'run_command', args: { CommandLine: longText } },
  }, { PATH: 'C:\\Windows\\System32', TEMP: tmpRoot }));
  assert.equal(fast.status, 0);
  assert.equal(fast.stderr, '');
  assert.deepEqual(JSON.parse(fast.stdout), { decision: 'allow' });
  assert(!fs.readdirSync(tmpRoot).some(name => name.startsWith('gemini-advisor-')));
  assert.equal(preTool(cmds.commandGate, 'run_command', { CommandLine: longText + 'git push' }).decision, 'deny');
  console.log('PASS 8: Windows long UTF-8 and batch metacharacters with and without Python');

  const review = () => preTool(cmds.commandGate, 'call_mcp_tool', {
    ServerName: 'gemini-advisor_codex', ToolName: 'advisor_review',
  });
  for (let i = 0; i < 2; i++) {
    assert.equal(review().decision, 'allow');
    const log = path.join(tmpRoot, `审查 ${i}`, 'transcript.jsonl');
    fs.mkdirSync(path.dirname(log));
    fs.writeFileSync(path.join(path.dirname(log), 'transcript_full.jsonl'), JSON.stringify({
      type: 'PLANNER_RESPONSE', tool_calls: [{ name: 'send_message', args: { Message: 'Verdict: REJECT\nBlocking: 1' } }],
    }));
    append(4 + 2 * i, { type: 'PLANNER_RESPONSE', tool_calls: [{ name: 'invoke_subagent', args: {
      Prompt: 'Review: P1 unit=all\nFiles: ["src/app.js"]\nread-only', Role: 'review',
    } }] });
    append(5 + 2 * i, { type: 'GENERIC', content: {
      conversationId: `child-${i}`, logAbsoluteUri: pathToFileURL(log).href,
    } });
  }
  const third = review();
  assert.equal(third.decision, 'deny');
  assert.match(third.reason, /Stop patching/);
  assert(!fs.existsSync(path.join(workDir, '.gemini-advisor', 'state')));
  console.log('PASS 9: Windows subagent file URIs and third review denied');

  fs.writeFileSync(transcriptPath, '');
  append(0, { type: 'PLANNER_RESPONSE', content: [
    'Plan-ID: P3',
    '| Unit | Who | Basis | Files |',
    '| --- | --- | --- | --- |',
    '| api | work | backend | src/Api/App.js |',
    '| docs | self | documentation | README.md |',
  ].join('\n') });
  append(1, { type: 'USER_INPUT', source: 'USER_EXPLICIT', content: '批准 P3' });
  const api = path.join(workDir, 'src', 'api', 'app.js');
  const editApi = () => preTool(cmds.editGate, 'edit_file', { Path: api });
  const locked = editApi();
  assert.equal(locked.decision, 'deny');
  assert.match(locked.reason, /delegated unit/);
  const receipts = path.join(workDir, '.gemini-advisor', 'receipts');
  fs.mkdirSync(receipts);
  function complete(key, fields) {
    const spec_hash = key.repeat(64);
    fs.writeFileSync(path.join(receipts, spec_hash + '.json'), JSON.stringify({
      spec_hash, plan_id: 'P3', producer: 'codex', error_class: 'complete',
      finished_at: new Date().toISOString(), cwd: workDir, ...fields,
    }));
  }
  complete('a', { scene: 'work', unit_names: ['api'], spec_files: ['src/api/app.js'] });
  assert.equal(editApi().decision, 'allow');
  const readme = path.join(workDir, 'readme.md');
  fs.writeFileSync(readme, 'Windows');
  append(2, { type: 'PLANNER_RESPONSE', tool_calls: [{ name: 'write_file', args: { Path: readme } }] });
  const log = path.join(tmpRoot, 'api-review.jsonl');
  fs.writeFileSync(log, JSON.stringify({
    type: 'PLANNER_RESPONSE', tool_calls: [{ name: 'send_message', args: { Message: 'Verdict: ACCEPT\nBlocking: 0' } }],
  }));
  append(3, { type: 'PLANNER_RESPONSE', tool_calls: [{ name: 'invoke_subagent', args: {
    Prompt: `Review: P3 unit=api  \nFiles: ${JSON.stringify([api])}\nread-only`, Role: 'review',
  } }] });
  append(4, { type: 'GENERIC', content: { conversationId: 'api-review', logAbsoluteUri: pathToFileURL(log).href } });
  function stop() {
    const result = parseOut(runGoCmdHook(cmds.receiptGate, { ...session, hookEventName: 'Stop' }));
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stderr, '');
    return JSON.parse(result.stdout);
  }
  assert.equal(stop().decision, 'continue');
  complete('b', {
    scene: 'review', verdict: 'ACCEPT', blocking_count: 0, review_frozen_at: new Date().toISOString(),
    review_files: ['readme.md'], review_sha256: { 'readme.md': createHash('sha256').update(fs.readFileSync(readme)).digest('hex') },
  });
  assert.deepEqual(stop(), { decision: 'allow' });
  fs.appendFileSync(readme, ' changed');
  assert.equal(stop().decision, 'continue');
  console.log('PASS 10: Windows mixed-case delegation, R3 release, review closure and changed bytes');

  assert.equal(fs.existsSync(path.join(homeDir, '.gemini-advisor', 'telemetry.jsonl')), false);
  assert.equal(fs.existsSync(path.join(pluginDir, 'NUL')), false, 'stray NUL file created');
} finally {
  fs.rmSync(tmpRoot, { recursive: true, force: true });
}
