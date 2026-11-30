import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
const children = new Set();
let stopping = false;
function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const child of children) child.kill('SIGTERM');
  process.exitCode = code;
}
process.on('SIGINT', () => stop());
process.on('SIGTERM', () => stop());
function run(command, args, cwd) {
  const child = spawn(command, args, { cwd, stdio: 'inherit' });
  children.add(child);
  child.on('error', error => { console.error(`Cannot start ${command}: ${error.message}`); stop(1); });
  child.on('exit', code => { children.delete(child); if (!stopping) stop(code ?? 1); });
  return child;
}
async function ready() {
  try {
    const response = await fetch('http://127.0.0.1:8001/api/v1/ready', { signal: AbortSignal.timeout(2000) });
    return response.ok && (await response.json()).service === 'invento';
  } catch { return false; }
}
if (!await ready()) {
  run(`${root}.venv/bin/python`, ['-m', 'app.serve'], `${root}backend`);
  for (let attempt = 0; attempt < 90 && !stopping; attempt++) {
    if (await ready()) break;
    await new Promise(resolve => setTimeout(resolve, 500));
  }
}
if (!stopping && !await ready()) {
  console.error('Inventory API is not ready. Review the database error above.');
  stop(1);
}
if (!stopping) {
  console.log('Inventory connected. Opening frontend on http://localhost:3427');
  run(process.execPath, ['node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '3427'], root);
}
