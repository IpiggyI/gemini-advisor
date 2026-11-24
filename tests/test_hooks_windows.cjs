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
const receiptCmd = hooksJson['receipt-gate'].Stop[0].command;
const routeCmd = hooksJson['route-gate'].PreToolUse[0].hooks[0].command;

// Copy plugin to a local Windows temp path containing spaces and parentheses to
// exercise cmd.exe quoting and avoid UNC working-directory fallback.
const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'gemini advisor (hooks) '));
const pluginDir = path.join(tmpRoot, 'gemini-advisor');
const workDir = path.join(tmpRoot, '工作区');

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
  // Mirrors Go's syscall.EscapeArg for exec.Command("cmd", "/c", command).
  if (!/[ \t"]/.test(arg)) return arg;
  let out = '"';
  let slashes = 0;
  for (const ch of arg) {
    if (ch === '\\') {
      slashes += 1;
    } else if (ch === '"') {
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
  const env = { ...process.env, PLUGIN_ROOT: pluginDir, ...extraEnv };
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
  const stdout = result.stdout.toString('utf8');
  const stderr = result.stderr.toString('utf8');
  return { status: result.status, stdout, stderr };
}

try {
  copyTree(srcPlugin, pluginDir);
  fs.mkdirSync(path.join(workDir, '.gemini-advisor', 'pending'), { recursive: true });
  fs.writeFileSync(
    path.join(workDir, '.gemini-advisor', 'pending', 'win-job.json'),
    JSON.stringify({ task: 'win-test' }),
  );

  // 1. PreToolUse route-gate allow with Chinese UTF-8 payload
  const rAllow = parseOut(runGoCmdHook(routeCmd, {
    hookEventName: 'PreToolUse',
    lastUserInput: '中文输入测试 & | > < %PATH%',
    toolCall: {
      id: 'tc-win-1',
      name: 'swarm',
      args: {
        action: 'add',
        name: 'worker-win',
        model: 'gemini-4-hydrogen-high',
        brief: 'Route: role=worker tier=mainstay dial=gemini-4-hydrogen[high]\nWindows 中文任务',
      },
    },
  }));
  assert.equal(rAllow.status, 0, rAllow.stderr);
  assert.equal(rAllow.stderr, '', rAllow.stderr);
  assert.deepEqual(JSON.parse(rAllow.stdout), { decision: 'allow' });
  console.log('PASS 1: Windows cmd /c route-gate allow (UTF-8)');

  // 2. PreToolUse route-gate deny with Chinese UTF-8 payload
  const rDeny = parseOut(runGoCmdHook(routeCmd, {
    hookEventName: 'PreToolUse',
    toolCall: {
      id: 'tc-win-2',
      name: 'swarm',
      args: {
        action: 'add',
        name: 'worker-win',
        model: 'gemini-4-carbon-medium',
        brief: 'Route: role=worker tier=crux dial=gemini-4-carbon[medium]\n缺少依据',
      },
    },
  }));
  assert.equal(rDeny.status, 0, rDeny.stderr);
  assert.equal(rDeny.stderr, '', rDeny.stderr);
  const denyJson = JSON.parse(rDeny.stdout);
  assert.equal(denyJson.decision, 'deny');
  assert(denyJson.reason.includes('basis is required at crux'), denyJson.reason);
  console.log('PASS 2: Windows cmd /c route-gate deny (UTF-8)');

  // 3. Stop receipt-gate blocks with Chinese cwd and Chinese lastUserInput
  const rStop = parseOut(runGoCmdHook(receiptCmd, {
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
  console.log('PASS 3: Windows cmd /c receipt-gate continue (UTF-8 cwd + prompt)');

  // 4. Fail-open when PATH has no Python runtime
  const rNoPy = parseOut(runGoCmdHook(routeCmd, {
    hookEventName: 'PreToolUse',
    toolCall: { id: 'tc-win-3', name: 'swarm', args: { action: 'add', name: 'bad' } },
  }, { PATH: 'C:\\Windows\\System32' }));
  assert.equal(rNoPy.status, 0, rNoPy.stderr);
  assert.deepEqual(JSON.parse(rNoPy.stdout), { decision: 'allow' });
  assert(rNoPy.stderr.includes('route gate skipped: python runtime missing'), rNoPy.stderr);
  console.log('PASS 4: Windows cmd /c fail-open without Python');

  // 5. Fail-open when PATH contains only WindowsApps stub + System32
  const winApps = path.join(process.env.LOCALAPPDATA || '', 'Microsoft', 'WindowsApps');
  if (winApps && fs.existsSync(winApps)) {
    const rStub = parseOut(runGoCmdHook(receiptCmd, {
      hookEventName: 'Stop',
      cwd: workDir,
      terminationReason: 'NO_TOOL_CALL',
    }, { PATH: `${winApps};C:\\Windows\\System32` }));
    assert.equal(rStub.status, 0, rStub.stderr);
    assert.deepEqual(JSON.parse(rStub.stdout), { decision: 'allow' });
    assert(rStub.stderr.includes('receipt gate skipped: python runtime missing'), rStub.stderr);
    console.log('PASS 5: Windows cmd /c fail-open with WindowsApps stub only');
  } else {
    console.log('SKIP 5: WindowsApps directory not present');
  }

  // 6. Fallback to python.exe when py.exe is absent from PATH
  const wherePy = spawnSync('where', ['python.exe'], { encoding: 'utf8' });
  const realPythonDirs = (wherePy.stdout || '')
    .split(/\r?\n/)
    .map(line => line.trim())
    .filter(line => line && !line.toLowerCase().includes('\\microsoft\\windowsapps\\'))
    .map(line => path.dirname(line));
  if (realPythonDirs.length > 0) {
    const fallbackPath = `${realPythonDirs[0]};C:\\Windows\\System32`;
    const rFallback = parseOut(runGoCmdHook(routeCmd, {
      hookEventName: 'PreToolUse',
      toolCall: {
        id: 'tc-win-4',
        name: 'swarm',
        args: { action: 'add', name: 'bad-member', brief: 'missing' },
      },
    }, { PATH: fallbackPath }));
    assert.equal(rFallback.status, 0, rFallback.stderr);
    assert.equal(rFallback.stderr, '', rFallback.stderr);
    assert.equal(JSON.parse(rFallback.stdout).decision, 'deny');
    console.log('PASS 6: Windows cmd /c python.exe fallback without py.exe');
  } else {
    console.log('SKIP 6: standalone python.exe not found');
  }

  assert.equal(fs.existsSync(path.join(pluginDir, 'NUL')), false, 'stray NUL file created');
} finally {
  fs.rmSync(tmpRoot, { recursive: true, force: true });
}
