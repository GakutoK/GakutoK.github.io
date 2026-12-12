import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { join, relative, sep } from 'node:path';

const execute = promisify(execFile);
const root = fileURLToPath(new URL('../', import.meta.url));

export default function publicAssets() {
    async function sanitize(logger) {
        try {
            const { stdout } = await execute('python3', [join(root, 'scripts/check-public-assets.py'), '--sanitize'], { cwd: root });
            for (const line of stdout.trim().split('\n')) {
                if (line.startsWith('Sanitized') || line.startsWith('Moved local')) logger.info(line);
            }
        } catch (error) {
            throw new Error(`Public image cleanup failed.\n${error.stdout || error.stderr || error.message}`);
        }
    }

    return {
        name: 'portfolio-public-assets',
        hooks: {
            'astro:config:setup': async ({ command, logger, updateConfig }) => {
                if (command === 'dev' || command === 'build') await sanitize(logger);
                updateConfig({ vite: { server: {
                    fs: { deny: [
                        // Preserve Vite's default deny rules and hide local originals.
                        '.env', '.env.*', '*.{crt,pem,key,p12,pfx,cer,der}', '.npmrc', '.yarnrc.yml', '**/.git/**', '**/.local-artifacts/**',
                    ] },
                    watch: { ignored: ['**/.local-artifacts/**'], awaitWriteFinish: { stabilityThreshold: 200, pollInterval: 50 } },
                } } });
            },
            'astro:server:setup': ({ server, logger }) => {
                let timer;
                let queue = Promise.resolve();
                const onChange = path => {
                    const name = relative(root, path).split(sep).join('/');
                    if (!(name.startsWith('public/') || name === 'src/data/life.json')) return;
                    if (name.endsWith('.tmp')) return;
                    clearTimeout(timer);
                    timer = setTimeout(() => {
                        queue = queue.then(() => sanitize(logger)).catch(error => logger.error(error.message));
                    }, 100);
                };
                server.watcher.add([join(root, 'public'), join(root, 'src/data/life.json')]);
                server.watcher.on('add', onChange).on('change', onChange);
                server.httpServer?.once('close', () => {
                    clearTimeout(timer);
                    server.watcher.off('add', onChange).off('change', onChange);
                });
            },
        },
    };
}
