import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { check, layerOf } from './check-architecture.mjs';

const repo = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(join(repo, 'web', 'package.json'))('typescript');

function tree(files) {
  const root = mkdtempSync(join(tmpdir(), 'diablo-arch-'));
  for (const [path, text] of Object.entries(files)) {
    mkdirSync(dirname(join(root, path)), { recursive: true });
    writeFileSync(join(root, path), text);
  }
  return root;
}

const manifests = {
  'app/package.json': '{"name":"diablo-app"}',
  'web/package.json': '{"name":"web"}',
  'phone/package.json': '{"name":"diablo-phone"}',
  'packages/hub/package.json': '{"name":"@diablo/hub"}',
};

test('the repo keeps its layers', () => {
  assert.deepEqual(check(repo, ts), []);
});

test('crossing imports are caught by path and by package name, type-only and dynamic too', () => {
  const root = tree({
    ...manifests,
    'app/src/a.ts': "import { x } from '../../web/src/x';\n",
    'app/src/b.ts': "import type { Y } from 'diablo-phone/src/y';\n",
    'packages/hub/src/c.ts': "export async function z() { return import('../../../app/src/z'); }\n",
    'web/src/d.tsx': "export { w } from '../../app/src/w';\n",
  });
  try {
    const failures = check(root, ts);
    assert.equal(failures.length, 4, failures.join('\n'));
    assert.match(failures.join('\n'), /app\/src\/a\.ts: \.\.\/\.\.\/web\/src\/x reaches into web\//);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('shared code, assets, dependencies and node_modules are allowed', () => {
  const root = tree({
    ...manifests,
    'app/src/a.ts': "import { hub } from '@diablo/hub';\nimport face from '../../assets/faces/1.png';\nimport React from 'react';\n",
    'web/src/b.ts': "import tokens from '../../design/tokens.json';\nimport { hub } from '@diablo/hub/src/client';\n",
    'phone/src/c.ts': "import { a } from '../../app/src/a';\n",
    'app/node_modules/x/index.js': "require('../../../web/src/x');\n",
  });
  try {
    assert.deepEqual(check(root, ts), []);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('layers are read from the path', () => {
  assert.equal(layerOf('packages/hub/src/index.ts'), 'packages/hub');
  assert.equal(layerOf('app'), 'app');
  assert.equal(layerOf('application/x.ts'), null);
  assert.equal(layerOf('design/tokens.json'), null);
});
