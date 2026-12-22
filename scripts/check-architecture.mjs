import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

export const RULES = {
  app: ['web', 'phone', 'desktop'],
  'packages/hub': ['app', 'web', 'phone', 'desktop'],
  web: ['app', 'desktop'],
  desktop: ['app', 'phone'],
};
const LAYERS = ['packages/hub', 'app', 'web', 'phone', 'desktop'];
const SKIP = new Set(['node_modules', 'dist', '.expo', 'android', 'ios', 'build', 'web-build', 'coverage', 'out', 'release']);
const SOURCE = /\.(?:[cm]?[jt]sx?)$/;

function loadTypescript(root) {
  for (const layer of ['web', 'app', 'packages/hub', 'phone', 'desktop', '.']) {
    const manifest = join(root, layer, 'package.json');
    if (!existsSync(manifest)) continue;
    try {
      return createRequire(manifest)('typescript');
    } catch {}
  }
  throw new Error('typescript is not installed; run bun install first');
}

function* sources(directory) {
  if (!existsSync(directory)) return;
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (!SKIP.has(entry.name) && !entry.name.startsWith('.')) yield* sources(join(directory, entry.name));
    } else if (SOURCE.test(entry.name) && !entry.name.endsWith('.d.ts')) yield join(directory, entry.name);
  }
}

export function layerOf(path) {
  const normal = path.split(sep).join('/');
  return LAYERS.find((layer) => normal === layer || normal.startsWith(`${layer}/`)) ?? null;
}

function packageNames(root) {
  const names = new Map();
  for (const layer of LAYERS) {
    const manifest = join(root, layer, 'package.json');
    if (!existsSync(manifest)) continue;
    const { name } = JSON.parse(readFileSync(manifest, 'utf8'));
    if (name) names.set(name, layer);
  }
  return names;
}

export function targetOf(root, file, specifier, names) {
  if (specifier.startsWith('.')) return layerOf(relative(root, resolve(dirname(file), specifier)));
  const bare = specifier.startsWith('@') ? specifier.split('/').slice(0, 2).join('/') : specifier.split('/')[0];
  return names.get(bare) ?? null;
}

export function check(root, ts = loadTypescript(root)) {
  const names = packageNames(root);
  const failures = [];
  for (const [layer, forbidden] of Object.entries(RULES)) {
    for (const file of sources(join(root, layer))) {
      const info = ts.preProcessFile(readFileSync(file, 'utf8'), true, true);
      for (const { fileName } of [...info.importedFiles, ...info.referencedFiles]) {
        const target = targetOf(root, file, fileName, names);
        if (target && forbidden.includes(target))
          failures.push(`${relative(root, file)}: ${fileName} reaches into ${target}/, which ${layer}/ may not import.`);
      }
    }
  }
  return failures;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
  const failures = check(root);
  if (failures.length) {
    console.error(failures.join('\n'));
    process.exitCode = 1;
  } else console.log('Architecture boundaries passed.');
}
