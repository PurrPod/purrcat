/**
 * PurrCat 分发构建：后端 → 桌面应用 → payload → 便携安装器。
 *
 * 顺序不可颠倒：先 PyInstaller 产出 dist/main，再 electron-builder 打包桌面端，
 * 然后把 win-unpacked 压成 payload.7z，最后用它打便携版安装器。
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const BUILD_DIR = path.join(ROOT, 'build');
const DIST_DIR = path.join(ROOT, 'dist');
const RELEASE_DIR = path.join(ROOT, 'release');
const INSTALLER_RELEASE = path.join(ROOT, 'release-installer');
const WIN_UNPACKED = path.join(RELEASE_DIR, 'win-unpacked');
const PAYLOAD = path.join(BUILD_DIR, 'payload.7z');
const PAYLOAD_META = path.join(BUILD_DIR, 'payload.json');
const SEVEN_ZIP_SRC = path.join(ROOT, 'node_modules', '7zip-bin', 'win', 'x64', '7za.exe');
const SEVEN_ZIP_BIN = path.join(BUILD_DIR, '7za.exe');
const BUILDER_CLI = path.join(ROOT, 'node_modules', 'electron-builder', 'cli.js');

const args = new Set(process.argv.slice(2));
const skipBackend = args.has('--skip-backend');

function log(message) {
  console.log(`\n=== ${message}`);
}

function fail(message) {
  console.error(`\n[x] ${message}`);
  process.exit(1);
}

function run(command, commandArgs, options = {}) {
  log(`${path.basename(command)} ${commandArgs.join(' ')}`);
  const result = spawnSync(command, commandArgs, {
    cwd: options.cwd || ROOT,
    stdio: 'inherit',
    shell: !!options.shell,
    env: { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' },
  });
  if (result.error) fail(result.error.message);
  if (result.status !== 0) fail(`命令失败（退出码 ${result.status}）: ${command}`);
}

function requireFile(file, label) {
  if (!fs.existsSync(file)) fail(`缺少${label}: ${file}`);
}

function dirSize(target) {
  let total = 0;
  let files = 0;
  const stack = [target];
  while (stack.length) {
    const current = stack.pop();
    for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
      const full = path.join(current, entry.name);
      if (entry.isDirectory()) {
        stack.push(full);
      } else if (entry.isFile()) {
        total += fs.statSync(full).size;
        files += 1;
      }
    }
  }
  return { bytes: total, files };
}

// 1. 清理过期产物
log('清理过期产物');
const cleanTargets = skipBackend ? [RELEASE_DIR, INSTALLER_RELEASE] : [DIST_DIR, RELEASE_DIR, INSTALLER_RELEASE];
for (const target of cleanTargets) {
  fs.rmSync(target, { recursive: true, force: true });
}
for (const file of [PAYLOAD, PAYLOAD_META, SEVEN_ZIP_BIN]) {
  fs.rmSync(file, { force: true });
}

// 2. 共享运行时 + 宿主构建
run(process.execPath, ['scripts/sync-vendor.mjs']);
run(process.platform === 'win32' ? 'npm.cmd' : 'npm', ['run', 'build:ui'], {
  cwd: ROOT,
  shell: true,
});

// 3. 后端打包
if (!skipBackend) {
  run('uv', ['run', 'pyinstaller', 'main.spec', '--noconfirm', '--clean']);
}

const internal = path.join(DIST_DIR, 'main', '_internal');
const builtinRoot = path.join(internal, 'ui', 'web-minimal', 'plugins', 'builtin');
const builtin = fs.existsSync(builtinRoot)
  ? fs.readdirSync(builtinRoot, { withFileTypes: true }).filter((entry) => entry.isDirectory())
  : [];
if (builtin.length !== 11) {
  fail(`内置插件数量异常（期望 11，实际 ${builtin.length}）: ${builtinRoot}`);
}
requireFile(path.join(internal, 'ui', 'web-minimal', 'assets', 'host.js'), '宿主构建产物');
requireFile(path.join(internal, 'ui', 'web-minimal', 'shared', 'manifest.json'), '共享运行时清单');
requireFile(path.join(internal, 'scripts', 'acp_relay.py'), 'ACP 转接脚本');
requireFile(path.join(DIST_DIR, 'main', 'main.exe'), '后端可执行文件');

// 4. 桌面端未压缩目录
run(process.execPath, [BUILDER_CLI, '--win', '--dir'], { cwd: ROOT });
requireFile(path.join(WIN_UNPACKED, 'PurrCat.exe'), '桌面端可执行文件');
requireFile(path.join(WIN_UNPACKED, 'resources', 'backend', 'main.exe'), '包内后端');

// 5. payload
const appPackage = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
const unpacked = dirSize(WIN_UNPACKED);
log(`生成 payload.7z（${(unpacked.bytes / 1024 / 1024).toFixed(0)} MB / ${unpacked.files} 个文件）`);
fs.mkdirSync(BUILD_DIR, { recursive: true });
requireFile(SEVEN_ZIP_SRC, '7za.exe');
run(SEVEN_ZIP_SRC, ['a', '-t7z', '-mx=7', '-mmt=on', PAYLOAD, '.'], { cwd: WIN_UNPACKED });
requireFile(PAYLOAD, 'payload.7z');

const payloadBytes = fs.statSync(PAYLOAD).size;
log(`payload.7z 完成：${(payloadBytes / 1024 / 1024).toFixed(0)} MB`);
fs.writeFileSync(
  PAYLOAD_META,
  JSON.stringify(
    {
      appVersion: appPackage.version,
      bytes: unpacked.bytes,
      files: unpacked.files,
      compressedBytes: payloadBytes,
      builtAt: new Date().toISOString(),
    },
    null,
    2
  ),
  'utf8'
);
fs.copyFileSync(SEVEN_ZIP_SRC, SEVEN_ZIP_BIN);

// 6. 便携安装器
run(process.execPath, [BUILDER_CLI, '--config', 'electron-builder.yml', '--win', 'portable'], {
  cwd: path.join(ROOT, 'installer'),
});

const artifacts = fs.existsSync(INSTALLER_RELEASE)
  ? fs.readdirSync(INSTALLER_RELEASE).filter((name) => name.endsWith('.exe'))
  : [];
if (!artifacts.length) fail(`安装器产物缺失: ${INSTALLER_RELEASE}`);

log('构建完成');
for (const name of artifacts) {
  const file = path.join(INSTALLER_RELEASE, name);
  console.log(`  ${file}  ${(fs.statSync(file).size / 1024 / 1024).toFixed(0)} MB`);
}
