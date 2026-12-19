// Run with native Windows Node: node tests/test_runner_lifecycle_windows.cjs
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {spawn, spawnSync} = require('node:child_process');
const assert = require('node:assert/strict');
if (process.platform !== 'win32') {
  console.log('SKIP native Windows process tests: requires Windows Node');
  process.exit(0);
}
const root = path.resolve(__dirname, '..');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'gemini-native-'));
const fixture = path.join(tmp, 'fixture.cjs');
const preload = path.join(tmp, 'preload.cjs');
fs.writeFileSync(preload, `
const cp = require('node:child_process');
const real = cp.spawn;
cp.spawn = (cmd, args, opts) => {
  if (['codex', 'git'].includes(cmd) ||
      (cmd === 'taskkill' && process.env.KILL_MODE === 'hang')) {
    return real(process.execPath, [process.env.FIXTURE, cmd, ...args], opts);
  }
  return real(cmd, args, opts);
};
require('node:module').syncBuiltinESMExports();
`);
fs.writeFileSync(fixture, `
const fs = require('node:fs');
const {spawn} = require('node:child_process');
const args = process.argv.slice(3), cmd = process.argv[2];
if (cmd === 'git' || args.includes('--version')) process.exit(0);
if (cmd === 'taskkill') {
  fs.appendFileSync(process.env.PIDS, process.pid + '\\n');
  setInterval(() => {}, 1000);
} else {
  if (!process.env.KILL_MODE) fs.writeFileSync('scope/file.txt', 'changed');
  const child = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], {
    detached: true, stdio: ['ignore', process.stdout, process.stderr],
    env: {...process.env, NODE_OPTIONS: ''},
  });
  child.unref();
  fs.appendFileSync(process.env.PIDS, process.pid + '\\n' + child.pid + '\\n');
  console.log(JSON.stringify({type:'thread.started', thread_id:'native-session'}));
  console.log(JSON.stringify({type:'item.completed', item:{type:'agent_message', text:'x'.repeat(262144)}}));
  console.log(JSON.stringify({type:'turn.completed'}));
  if (process.env.KILL_MODE) setInterval(() => {}, 1000);
  else process.stdout.write('', () => process.exit(0));
}
`);
async function run(killMode) {
  const dir = path.join(tmp, 'codex-' + (killMode || 'exit'));
  const pluginRoot = path.join(dir, 'plugins', 'gemini-advisor');
  const scripts = path.join(pluginRoot, 'scripts');
  const preambles = path.join(pluginRoot, 'skills', 'orchestration');
  const cwd = path.join(dir, 'work');
  const homeDir = path.join(dir, 'home');
  for (const folder of [scripts, preambles, cwd, homeDir]) fs.mkdirSync(folder, {recursive: true});
  const runner = path.join(scripts, 'run-codex.mjs');
  fs.copyFileSync(path.join(root, 'plugins', 'gemini-advisor', 'plugin.json'), path.join(pluginRoot, 'plugin.json'));
  for (const name of ['run-codex.mjs', 'routing-profile.mjs', 'runner-common.mjs']) {
    fs.copyFileSync(path.join(root, 'plugins', 'gemini-advisor', 'scripts', name), path.join(scripts, name));
  }
  const table = '| Scene | Mode | Default | Escalation |\n|---|---|---|---|\n' +
    [
      '| plan | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |',
      '| check | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |',
      '| work | implement | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |',
      '| review | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |',
    ].join('\n') + '\n';
  fs.writeFileSync(
    path.join(preambles, 'routing-profile.md'),
    '## Codex scenes\n\n' + table + '\n## Session reuse windows\n\n- codex lane: 1 hour\n',
  );
  fs.writeFileSync(path.join(preambles, 'lane-preamble.md'), 'Fixture preamble');
  fs.writeFileSync(path.join(preambles, 'lane-preamble-report.md'), 'Fixture report preamble');
  const specPath = path.join(cwd, '.gemini-advisor', 'pending', 'job.json');
  fs.mkdirSync(path.dirname(specPath), {recursive:true});
  fs.mkdirSync(path.join(cwd, 'scope'));
  fs.writeFileSync(specPath, JSON.stringify({
    scene:killMode ? 'check' : 'work', objective:'native pipes', files:['scope\\file.txt'], interfaces:'none', constraints:'none',
    verification:killMode ? [] : ['echo verified'], model:'gpt-6.3-astra', effort:'medium',
    ...(killMode ? {timeout_sec:0.3} : {}),
  }));
  const pids = path.join(dir, 'pids');
  const started = Date.now();
  const child = spawn(process.execPath, [runner, '--spec', specPath, '--cwd', cwd], {
    env:{...process.env, HOME: homeDir, USERPROFILE: homeDir, NODE_OPTIONS:'--require=' + preload, FIXTURE:fixture, PIDS:pids,
         KILL_MODE:killMode},
    stdio:['ignore','pipe','pipe'],
  });
  let stdout = '', stderr = '';
  child.stdout.on('data', data => stdout += data);
  child.stderr.on('data', data => stderr += data);
  const timer = setTimeout(() => child.kill(), 8000);
  try {
    const code = await new Promise(resolve => child.once('close', resolve));
    const elapsed = Date.now() - started;
    const receipt = JSON.parse(stdout);
    assert.equal(fs.existsSync(path.join(homeDir, '.gemini-advisor', 'telemetry.jsonl')), false);
    assert.equal(code, killMode ? 1 : 0, stderr);
    assert.equal(receipt.error_class, killMode ? 'timeout' : 'complete', stderr);
    assert.equal(receipt.model_used, 'gpt-6.3-astra');
    assert(elapsed < 6500, elapsed);
    assert.equal(receipt.codex_final_message, 'x'.repeat(262144));
    assert.deepEqual(receipt.changed_files, killMode ? [] : ['scope/file.txt']);
    assert.equal(receipt.dirty_baseline, null);
    const receiptDir = path.join(cwd, '.gemini-advisor', 'receipts');
    const receipts = fs.readdirSync(receiptDir).filter(name => name.endsWith('.json'));
    if (killMode) {
      assert.equal(receipt.report, receipt.codex_final_message);
    } else {
      const log = path.join(cwd, receipt.verification[0].output_log);
      assert.match(fs.readFileSync(log, 'utf8'), /verified/);
    }
    assert.equal(receipts.length, 1);
    assert.deepEqual(JSON.parse(fs.readFileSync(path.join(receiptDir, receipts[0]), 'utf8')), receipt);
    assert.equal(fs.existsSync(specPath), Boolean(killMode));
    assert.deepEqual(fs.readdirSync(path.join(cwd, '.gemini-advisor', 'running')), []);
    if (killMode !== 'timeout') assert.equal(receipt.end_to_close_ms, null);
    if (killMode) {
      assert.deepEqual(receipt.verification, []);
      if (killMode === 'hang') assert(stderr.includes('taskkill failed'), stderr);
    } else {
      assert.equal(receipt.exit_status, 0);
      const descendant = Number(fs.readFileSync(pids, 'utf8').trim().split(/\s+/)[1]);
      process.kill(descendant, 0);
    }
    console.log('PASS native Windows codex ' + (killMode || 'inherited') + ' ' + elapsed + 'ms');
  } finally {
    clearTimeout(timer);
    if (fs.existsSync(pids)) {
      for (const pid of fs.readFileSync(pids, 'utf8').trim().split(/\s+/)) {
        spawnSync('taskkill', ['/pid', pid, '/T', '/F'], {stdio:'ignore'});
      }
    }
  }
}
(async () => {
  try {
    await run('');
    await run('timeout');
    await run('hang');
  } finally {
    fs.rmSync(tmp, {recursive:true, force:true});
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
