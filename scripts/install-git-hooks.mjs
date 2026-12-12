import { execFileSync } from 'node:child_process';
import { chmodSync, existsSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join, resolve } from 'node:path';

const root = fileURLToPath(new URL('../', import.meta.url));
if (!existsSync(join(root, '.git')) || process.env.CI) process.exit(0);
const git = args => execFileSync('git', args, { cwd: root, encoding: 'utf8' }).trim();
let current = '';
try { current = git(['config', '--get', 'core.hooksPath']); } catch { /* No hooks path configured. */ }
if (current && current !== '.githooks') {
    throw new Error('Existing Git hooks were preserved. Add the portfolio hooks to your current hook setup.');
}
if (!current) {
    const defaults = resolve(root, git(['rev-parse', '--git-path', 'hooks']));
    if (existsSync(defaults) && readdirSync(defaults).some(name => !name.endsWith('.sample'))) {
        throw new Error('Existing Git hooks were preserved. Add the portfolio hooks to your current hook setup.');
    }
}
for (const name of ['pre-commit', 'pre-push']) chmodSync(join(root, '.githooks', name), 0o755);
git(['config', '--local', 'core.hooksPath', '.githooks']);
console.log('Automatic photo cleanup and pre-push image checks enabled.');
