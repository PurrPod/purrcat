// PurrCat 安装器主进程：窗口、路径校验、payload 解压、命令/快捷方式注册与依赖部署
const { app, BrowserWindow, Menu, dialog, ipcMain, shell, net } = require('electron');
const path = require('path');
const fs = require('fs');
const fsp = fs.promises;
const os = require('os');
const { spawn } = require('child_process');

const MIN_FREE_BYTES = 500 * 1024 * 1024;
const SETTINGS_FILE = path.join(os.homedir(), '.purrcat', 'settings.json');
const DEFAULT_DATA_ROOT_NAME = 'purrcat_data';
const APP_EXE = 'PurrCat.exe';
const APP_ID = 'com.purrpod.purrcat';
const UNINSTALL_REG_KEY =
  'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\PurrCat';
const START_MENU_GROUP = 'PurrCat';

let mainWindow = null;
let extractProcess = null;
let deployProcess = null;
let installCancelled = false;
let deployLines = [];
let deployItem = null;

app.setAppUserModelId('com.purrpod.purrcat.installer');

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 760,
    height: 600,
    minWidth: 700,
    minHeight: 500,
    frame: false,
    resizable: true,
    maximizable: false,
    backgroundColor: '#fdfdfd',
    title: 'PurrCat Setup',
    icon: path.join(__dirname, 'assets', 'app.ico'),
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      spellcheck: false,
    },
  });

  Menu.setApplicationMenu(null);
  mainWindow.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  mainWindow.once('ready-to-show', () => mainWindow.show());
  mainWindow.on('closed', () => {
    mainWindow = null;
  });
  mainWindow.on('close', () => {
    stopExtract();
    stopDeploy();
  });
}

function sendEvent(payload) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('installer:event', payload);
  }
}

function normalizeInputPath(input) {
  if (typeof input !== 'string') return '';
  let value = input.trim();
  if (
    (value.startsWith('"') && value.endsWith('"')) ||
    (value.startsWith("'") && value.endsWith("'"))
  ) {
    value = value.slice(1, -1).trim();
  }
  return value;
}

function findExistingAncestor(target) {
  let current = target;
  for (let i = 0; i < 20; i += 1) {
    if (fs.existsSync(current)) return current;
    const parent = path.dirname(current);
    if (parent === current) break;
    current = parent;
  }
  return null;
}

function isProtectedPrefix(target) {
  const prefixes = [process.env.ProgramFiles, process.env['ProgramFiles(x86)'], process.env.ProgramW6432]
    .filter(Boolean)
    .map((item) => path.resolve(item).toLowerCase());
  const lower = target.toLowerCase();
  return prefixes.some((prefix) => lower === prefix || lower.startsWith(prefix + path.sep));
}

function validatePath(input) {
  const raw = normalizeInputPath(input);
  if (!raw) return { ok: false, errorCode: 'empty' };
  if (!path.isAbsolute(raw)) return { ok: false, errorCode: 'notAbsolute' };

  const target = path.resolve(raw);
  if (isProtectedPrefix(target)) return { ok: false, errorCode: 'programFiles' };

  const parsed = path.parse(target);
  if (parsed.root.toLowerCase() === target.toLowerCase()) {
    return { ok: false, errorCode: 'fsRoot' };
  }

  let stat = null;
  try {
    stat = fs.statSync(target);
  } catch (error) {
    if (error.code !== 'ENOENT') return { ok: false, errorCode: 'inspectFailed' };
  }

  let existingInstall = false;

  if (stat) {
    if (!stat.isDirectory()) return { ok: false, errorCode: 'notDir' };
    let entries = [];
    try {
      entries = fs.readdirSync(target);
    } catch (error) {
      return { ok: false, errorCode: 'inspectFailed' };
    }
    existingInstall = fs.existsSync(path.join(target, APP_EXE));
    if (entries.length > 0 && !existingInstall) {
      return { ok: false, errorCode: 'dirNotEmpty' };
    }
    try {
      fs.accessSync(target, fs.constants.W_OK);
    } catch (error) {
      return { ok: false, errorCode: 'notWritable' };
    }
  } else {
    const parent = findExistingAncestor(path.dirname(target));
    if (!parent) return { ok: false, errorCode: 'parentMissing' };
    try {
      fs.accessSync(parent, fs.constants.W_OK);
    } catch (error) {
      return { ok: false, errorCode: 'parentNotWritable' };
    }
  }

  return { ok: true, path: target, existingInstall };
}

function validateDataRoot(input) {
  const raw = normalizeInputPath(input);
  if (!raw) return { ok: false, errorCode: 'empty' };
  if (!path.isAbsolute(raw)) return { ok: false, errorCode: 'notAbsolute' };

  const target = path.resolve(raw);
  const parsed = path.parse(target);
  if (parsed.root.toLowerCase() === target.toLowerCase()) {
    return { ok: false, errorCode: 'fsRoot' };
  }

  let stat = null;
  try {
    stat = fs.statSync(target);
  } catch (error) {
    if (error.code !== 'ENOENT') return { ok: false, errorCode: 'inspectFailed' };
  }

  if (stat) {
    if (!stat.isDirectory()) return { ok: false, errorCode: 'notDir' };
    try {
      fs.accessSync(target, fs.constants.W_OK);
    } catch (error) {
      return { ok: false, errorCode: 'notWritable' };
    }
  } else {
    const parent = findExistingAncestor(path.dirname(target));
    if (!parent) return { ok: false, errorCode: 'parentMissing' };
    try {
      fs.accessSync(parent, fs.constants.W_OK);
    } catch (error) {
      return { ok: false, errorCode: 'parentNotWritable' };
    }
  }

  return { ok: true, path: target };
}

function resolveResource(candidates) {
  return candidates.find((file) => file && fs.existsSync(file)) || null;
}

function resolvePayloadPath() {
  return resolveResource([
    path.join(process.resourcesPath || '', 'payload.7z'),
    path.join(__dirname, '..', 'build', 'payload.7z'),
  ]);
}

function resolvePayloadMeta() {
  const file = resolveResource([
    path.join(process.resourcesPath || '', 'payload.json'),
    path.join(__dirname, '..', 'build', 'payload.json'),
  ]);
  if (!file) return null;
  try {
    const data = JSON.parse(fs.readFileSync(file, 'utf8'));
    return data && typeof data === 'object' ? data : null;
  } catch (error) {
    return null;
  }
}

function resolve7zaPath() {
  return resolveResource([
    path.join(process.resourcesPath || '', '7za.exe'),
    path.join(__dirname, '..', 'node_modules', '7zip-bin', 'win', 'x64', '7za.exe'),
  ]);
}

function requiredBytes() {
  const meta = resolvePayloadMeta();
  const raw = meta && Number(meta.bytes) > 0 ? Number(meta.bytes) : MIN_FREE_BYTES;
  return Math.max(MIN_FREE_BYTES, Math.round(raw * 1.05));
}

async function getDiskSpace(input) {
  const validation = validatePath(input);
  const base = validation.ok
    ? findExistingAncestor(validation.path)
    : findExistingAncestor(path.dirname(path.resolve(normalizeInputPath(input) || '.')));

  const required = requiredBytes();
  if (!base) {
    return { required, available: required, sufficient: true };
  }

  try {
    const stats = await fsp.statfs(base);
    const available = Number(stats.bsize) * Number(stats.bavail);
    return { required, available, sufficient: available >= required };
  } catch (error) {
    return { required, available: 0, sufficient: false };
  }
}

function readExistingModel() {
  try {
    const file = path.join(os.homedir(), '.purrcat', 'model.json');
    const data = JSON.parse(fs.readFileSync(file, 'utf8'));
    const models = data && Array.isArray(data.models) ? data.models : [];
    const entry = models.find((item) => item && item.id) || null;
    if (!entry) return null;
    return {
      key: entry.id,
      model: entry.model || entry.id,
      baseUrl: entry.base_url || '',
      apiKey: (entry.api_keys && entry.api_keys[0]) || entry.api_key || '',
    };
  } catch (error) {
    return null;
  }
}

function readExistingSettings() {
  try {
    const data = JSON.parse(fs.readFileSync(SETTINGS_FILE, 'utf8'));
    return data && typeof data === 'object' && !Array.isArray(data) ? data : {};
  } catch (error) {
    return {};
  }
}

async function saveDataRoot(target) {
  await fsp.mkdir(path.dirname(SETTINGS_FILE), { recursive: true });
  const settings = readExistingSettings();
  settings.data_root = target;
  await fsp.writeFile(SETTINGS_FILE, JSON.stringify(settings, null, 4), 'utf8');
  await fsp.mkdir(target, { recursive: true });
}

function runPowerShell(command, options = {}) {
  return new Promise((resolve) => {
    const child = spawn(
      'powershell.exe',
      ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', command],
      { windowsHide: true, ...options }
    );
    let output = '';
    if (child.stdout) child.stdout.on('data', (chunk) => (output += chunk.toString('utf8')));
    if (child.stderr) child.stderr.on('data', (chunk) => (output += chunk.toString('utf8')));
    child.on('close', (code) => resolve({ ok: code === 0, code, output }));
    child.on('error', () => resolve({ ok: false, code: -1, output }));
  });
}

function psQuote(value) {
  return `'${String(value).replace(/'/g, "''")}'`;
}

async function stopRunningApp(installDir) {
  if (!installDir) return;
  const script = [
    `$root = ${psQuote(installDir)}`,
    `$procs = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {`,
    `  $_.ProcessId -ne $PID -and $_.ProcessId -ne ${process.pid} -and $_.ExecutablePath -and $_.ExecutablePath.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)`,
    `}`,
    `foreach ($p in $procs) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }`,
  ].join('\n');
  await runPowerShell(script);
  for (let i = 0; i < 20; i += 1) {
    const check = await runPowerShell(
      `$root = ${psQuote(installDir)}; @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase) }).Count`
    );
    if (check.ok && check.output.trim() === '0') return;
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
}

function stopExtract() {
  if (!extractProcess) return;
  installCancelled = true;
  try {
    spawn('taskkill', ['/pid', String(extractProcess.pid), '/T', '/F'], { windowsHide: true });
  } catch (error) {
    // 忽略结束进程失败
  }
  extractProcess = null;
}

function extractPayload(payloadPath, targetDir, onPercent) {
  return new Promise((resolve) => {
    const sevenZip = resolve7zaPath();
    if (!sevenZip) {
      resolve({ ok: false, message: 'missing7za' });
      return;
    }
    const child = spawn(sevenZip, ['x', payloadPath, `-o${targetDir}`, '-bsp1', '-y'], {
      windowsHide: true,
    });
    extractProcess = child;
    let buffer = '';

    const handle = (chunk) => {
      const text = chunk.toString('utf8');
      buffer += text;
      const parts = buffer.split(/[\r\n]+/);
      buffer = parts.pop() || '';
      for (const part of parts) {
        const match = part.match(/(\d{1,3})%/);
        if (match) onPercent(Math.min(100, parseInt(match[1], 10)));
      }
    };

    child.stdout.on('data', handle);
    child.stderr.on('data', handle);
    child.on('error', () => {
      extractProcess = null;
      resolve({ ok: false, message: 'extractFailed' });
    });
    child.on('close', (code) => {
      extractProcess = null;
      if (installCancelled) {
        resolve({ ok: false, cancelled: true });
        return;
      }
      resolve({ ok: code === 0, message: code === 0 ? '' : `7za exited with ${code}` });
    });
  });
}

function writeLauncherCmd(installDir) {
  const binDir = path.join(os.homedir(), '.local', 'bin');
  fs.mkdirSync(binDir, { recursive: true });
  // 命令文件保持纯 ASCII，安装路径（可能含中文）通过 PURRCAT_HOME 环境变量传递
  const content = [
    '@echo off',
    'rem PurrCat CLI launcher',
    'if "%PURRCAT_HOME%"=="" (',
    '  echo [PurrCat] PURRCAT_HOME is not set. Reinstall PurrCat.',
    '  exit /b 1',
    ')',
    'start "" "%PURRCAT_HOME%\\PurrCat.exe" %*',
    '',
  ].join('\r\n');
  fs.writeFileSync(path.join(binDir, 'purrcat.cmd'), content, 'ascii');
  // 清理源码模式遗留的 vbs 启动器
  const legacyVbs = path.join(binDir, 'purrcat-desktop.vbs');
  if (fs.existsSync(legacyVbs)) {
    try {
      fs.rmSync(legacyVbs);
    } catch (error) {
      // 忽略
    }
  }
  return binDir;
}

async function ensureUserPath(binDir) {
  const script = [
    `$bin = ${psQuote(binDir)}`,
    `$key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)`,
    `$userPath = $key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)`,
    `if ("$userPath" -notlike "*$bin*") {`,
    `  try { $kind = $key.GetValueKind('Path') } catch { $kind = [Microsoft.Win32.RegistryValueKind]::ExpandString }`,
    `  $next = if ([string]::IsNullOrEmpty($userPath)) { $bin } else { "$userPath;$bin" }`,
    `  $key.SetValue('Path', $next, $kind)`,
    `}`,
    `$key.Close()`,
  ].join('\n');
  const result = await runPowerShell(script);
  return result.ok;
}

async function setUserEnv(installDir) {
  const result = await runPowerShell(
    `[Environment]::SetEnvironmentVariable('PURRCAT_HOME', ${psQuote(installDir)}, 'User')`
  );
  return result.ok;
}

function createShortcut(linkPath, target, args, icon) {
  fs.mkdirSync(path.dirname(linkPath), { recursive: true });
  const operation = fs.existsSync(linkPath) ? 'update' : 'create';
  return shell.writeShortcutLink(linkPath, operation, {
    target,
    args: args || '',
    icon,
    iconIndex: 0,
    cwd: path.dirname(target),
    description: 'PurrCat',
    appUserModelId: APP_ID,
  });
}

function safeAppPath(name, fallback) {
  try {
    return app.getPath(name);
  } catch (error) {
    return fallback;
  }
}

function createShortcuts(installDir, options = {}) {
  const warnings = [];
  const exe = path.join(installDir, APP_EXE);
  const icon = exe;
  const desktopDir = safeAppPath('desktop', path.join(os.homedir(), 'Desktop'));
  const roamingDir = safeAppPath(
    'appData',
    process.env.APPDATA || path.join(os.homedir(), 'AppData', 'Roaming')
  );
  const wantDesktop = options.desktopShortcut !== false;
  const wantStartMenu = options.startMenu !== false;
  // 安装目录内始终保留卸载入口：用户不勾开始菜单时也能在安装文件夹里找到卸载
  if (!createShortcut(path.join(installDir, '卸载 PurrCat.lnk'), exe, '--uninstall', icon)) {
    warnings.push('uninstallShortcut');
  }
  if (wantDesktop) {
    try {
      const desktopLink = path.join(desktopDir, 'PurrCat.lnk');
      if (!createShortcut(desktopLink, exe, '', icon)) warnings.push('desktopShortcut');
    } catch (error) {
      warnings.push('desktopShortcut');
    }
  }
  if (wantStartMenu) {
    try {
      const groupDir = path.join(roamingDir, 'Microsoft', 'Windows', 'Start Menu', 'Programs', START_MENU_GROUP);
      if (!createShortcut(path.join(groupDir, 'PurrCat.lnk'), exe, '', icon)) {
        warnings.push('startMenuShortcut');
      }
      if (!createShortcut(path.join(groupDir, '卸载 PurrCat.lnk'), exe, '--uninstall', icon)) {
        warnings.push('uninstallShortcut');
      }
    } catch (error) {
      warnings.push('startMenuShortcut');
    }
  }
  return warnings;
}

async function directorySizeKb(target) {
  let bytes = 0;
  const stack = [target];
  while (stack.length) {
    const dir = stack.pop();
    let entries = [];
    try {
      entries = await fsp.readdir(dir, { withFileTypes: true });
    } catch (error) {
      continue;
    }
    for (const entry of entries) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        stack.push(full);
      } else if (entry.isFile()) {
        try {
          bytes += (await fsp.stat(full)).size;
        } catch (error) {
          // 单个文件读不到不影响整体估算
        }
      }
    }
  }
  return Math.max(1, Math.ceil(bytes / 1024));
}

async function writeUninstallRegistry(installDir, version) {
  const exe = path.join(installDir, APP_EXE);
  const estimatedKb = await directorySizeKb(installDir);
  const script = [
    `$key = ${psQuote(UNINSTALL_REG_KEY)}`,
    `New-Item -Path $key -Force | Out-Null`,
    `Set-ItemProperty -Path $key -Name DisplayName -Value 'PurrCat'`,
    `Set-ItemProperty -Path $key -Name DisplayVersion -Value ${psQuote(version)}`,
    `Set-ItemProperty -Path $key -Name Publisher -Value 'PurrPod'`,
    `Set-ItemProperty -Path $key -Name DisplayIcon -Value ${psQuote(`${exe},0`)}`,
    `Set-ItemProperty -Path $key -Name InstallLocation -Value ${psQuote(installDir)}`,
    `Set-ItemProperty -Path $key -Name UninstallString -Value ${psQuote(`"${exe}" --uninstall`)}`,
    `Set-ItemProperty -Path $key -Name QuietUninstallString -Value ${psQuote(`"${exe}" --uninstall --yes`)}`,
    `New-ItemProperty -Path $key -Name NoModify -Value 1 -PropertyType DWord -Force | Out-Null`,
    `New-ItemProperty -Path $key -Name NoRepair -Value 1 -PropertyType DWord -Force | Out-Null`,
    `New-ItemProperty -Path $key -Name EstimatedSize -Value ${estimatedKb} -PropertyType DWord -Force | Out-Null`,
  ].join('\n');
  const result = await runPowerShell(script);
  return result.ok;
}

async function removePathRecursive(target) {
  for (let i = 0; i < 5; i += 1) {
    try {
      await fsp.rm(target, { recursive: true, force: true });
      return true;
    } catch (error) {
      await new Promise((resolve) => setTimeout(resolve, 400));
    }
  }
  return false;
}

async function renameWithRetry(from, to, attempts = 8) {
  let lastError = null;
  for (let i = 0; i < attempts; i += 1) {
    try {
      fs.renameSync(from, to);
      return;
    } catch (error) {
      lastError = error;
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
  }
  throw lastError;
}

async function installTo(payload) {
  const validation = validatePath(payload && payload.installPath);
  if (!validation.ok) return validation;

  const dataRootValidation = validateDataRoot(payload && payload.dataRoot);
  if (!dataRootValidation.ok) return dataRootValidation;

  const payloadPath = resolvePayloadPath();
  if (!payloadPath) return { ok: false, errorCode: 'payloadMissing' };

  const installDir = validation.path;
  const disk = await getDiskSpace(installDir);
  if (disk.sufficient === false) return { ok: false, errorCode: 'insufficientSpace' };

  try {
    await saveDataRoot(dataRootValidation.path);
  } catch (error) {
    return { ok: false, errorCode: 'dataRootSaveFailed' };
  }

  installCancelled = false;
  sendEvent({ type: 'progress', stage: 'preparing', percent: 2 });
  await stopRunningApp(installDir);

  const stagingDir = `${installDir}.purrnew`;
  const backupDir = `${installDir}.purrold`;
  await removePathRecursive(stagingDir);

  sendEvent({ type: 'progress', stage: 'extracting', percent: 8 });
  const extracted = await extractPayload(payloadPath, stagingDir, (percent) => {
    const mapped = 8 + Math.round((percent / 100) * 77);
    sendEvent({ type: 'progress', stage: 'extracting', percent: mapped });
  });

  if (!extracted.ok) {
    await removePathRecursive(stagingDir);
    if (extracted.cancelled) {
      sendEvent({ type: 'error', errorCode: 'cancelled', message: '' });
      return { ok: false, errorCode: 'cancelled' };
    }
    return { ok: false, errorCode: 'extractFailed', message: extracted.message };
  }

  if (!fs.existsSync(path.join(stagingDir, APP_EXE))) {
    await removePathRecursive(stagingDir);
    return { ok: false, errorCode: 'payloadBroken' };
  }

  // 目录切换：旧目录先改名，失败可回滚
  let backupCreated = false;
  try {
    if (fs.existsSync(installDir)) {
      await removePathRecursive(backupDir);
      await renameWithRetry(installDir, backupDir);
      backupCreated = true;
    }
    await renameWithRetry(stagingDir, installDir);
  } catch (error) {
    if (backupCreated && !fs.existsSync(installDir)) {
      try {
        fs.renameSync(backupDir, installDir);
      } catch (rollbackError) {
        // 回滚失败时保留备份目录，交给用户手动恢复
      }
    }
    await removePathRecursive(stagingDir);
    return { ok: false, errorCode: 'swapFailed', message: error.message };
  }

  if (backupCreated) {
    removePathRecursive(backupDir);
  }

  sendEvent({ type: 'progress', stage: 'register', percent: 90 });
  const warnings = [];
  try {
    const binDir = writeLauncherCmd(installDir);
    if (!(await ensureUserPath(binDir))) warnings.push('envPath');
  } catch (error) {
    warnings.push('launcher');
  }
  if (!(await setUserEnv(installDir))) warnings.push('env');
  warnings.push(
    ...createShortcuts(installDir, {
      desktopShortcut: payload ? payload.desktopShortcut : true,
      startMenu: payload ? payload.startMenu : true,
    })
  );

  const meta = resolvePayloadMeta();
  const version = (meta && meta.appVersion) || app.getVersion();
  if (!(await writeUninstallRegistry(installDir, version))) warnings.push('registry');

  sendEvent({ type: 'progress', stage: 'done', percent: 100 });
  sendEvent({ type: 'done', path: installDir, version, warnings });
  return { ok: true, path: installDir, version, warnings };
}

// ===== 后端部署 CLI =====
function backendExe(installDir) {
  return path.join(installDir, 'resources', 'backend', 'main.exe');
}

function stopDeploy() {
  if (!deployProcess) return;
  try {
    spawn('taskkill', ['/pid', String(deployProcess.pid), '/T', '/F'], { windowsHide: true });
  } catch (error) {
    // 忽略
  }
  deployProcess = null;
  deployItem = null;
}

function runBackend(installDir, args, onLine) {
  return new Promise((resolve) => {
    const exe = backendExe(installDir);
    if (!fs.existsSync(exe)) {
      resolve({ ok: false, errorCode: 'backendMissing' });
      return;
    }
    const child = spawn(exe, args, {
      cwd: path.dirname(exe),
      windowsHide: true,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' },
    });
    deployProcess = child;
    let buffer = '';
    const events = [];
    const handle = (chunk) => {
      buffer += chunk.toString('utf8');
      const parts = buffer.split(/\r?\n/);
      buffer = parts.pop() || '';
      for (const raw of parts) {
        const line = raw.trim();
        if (!line) continue;
        if (line.startsWith('@@')) {
          try {
            events.push(JSON.parse(line.slice(2)));
            continue;
          } catch (error) {
            // 非 JSON 的 @@ 行按普通日志处理
          }
        }
        deployLines = [...deployLines, line].slice(-200);
        if (onLine) onLine(line);
      }
    };
    child.stdout.on('data', handle);
    child.stderr.on('data', handle);
    child.on('error', (error) => {
      deployProcess = null;
      resolve({ ok: false, message: error.message, events });
    });
    child.on('close', (code) => {
      deployProcess = null;
      resolve({ ok: code === 0, code, events });
    });
  });
}

ipcMain.handle('installer:get-defaults', async () => {
  const settings = readExistingSettings();
  const configuredDataRoot =
    typeof settings.data_root === 'string' && settings.data_root.trim()
      ? settings.data_root.trim()
      : '';
  const localAppData = process.env.LOCALAPPDATA || path.join(os.homedir(), 'AppData', 'Local');
  const meta = resolvePayloadMeta();
  return {
    version: (meta && meta.appVersion) || app.getVersion(),
    defaultPath: path.join(localAppData, 'Programs', 'PurrCat'),
    defaultDataRoot: configuredDataRoot || path.join(os.homedir(), DEFAULT_DATA_ROOT_NAME),
    dataRootConfigured: !!configuredDataRoot,
    existingModel: readExistingModel(),
    platform: process.platform,
  };
});

ipcMain.handle('installer:choose-directory', async (event, payload) => {
  const fallback = path.join(os.homedir(), 'purrcat');
  const requested =
    payload && typeof payload.defaultPath === 'string' ? payload.defaultPath.trim() : '';
  const initial =
    requested && path.isAbsolute(requested) && fs.existsSync(requested)
      ? requested
      : fs.existsSync(fallback)
        ? fallback
        : os.homedir();

  const result = await dialog.showOpenDialog(mainWindow, {
    title: (payload && payload.title) || 'Select folder',
    buttonLabel: 'Select',
    properties: ['openDirectory', 'createDirectory'],
    defaultPath: initial,
  });
  if (result.canceled || !result.filePaths.length) return null;
  return result.filePaths[0];
});

ipcMain.handle('installer:validate-path', async (event, target) => validatePath(target));

ipcMain.handle('installer:validate-data-root', async (event, target) => validateDataRoot(target));

ipcMain.handle('installer:disk-space', async (event, target) => getDiskSpace(target));

ipcMain.handle('installer:start-install', async (event, payload) => {
  if (extractProcess) return { ok: false, errorCode: 'busy' };
  return installTo(payload);
});

ipcMain.handle('installer:test-model', async (event, payload) => {
  const apiKey = (payload && payload.apiKey ? String(payload.apiKey) : '').trim();
  const modelRaw = (payload && payload.model ? String(payload.model) : '').trim();
  const baseRaw = (payload && payload.baseUrl ? String(payload.baseUrl) : '').trim();

  if (!apiKey) return { success: false, errorCode: 'missingKey' };
  if (!modelRaw) return { success: false, errorCode: 'missingModel' };
  if (!baseRaw) return { success: false, errorCode: 'missingBaseUrl' };

  let url;
  try {
    const withScheme = /^https?:\/\//i.test(baseRaw) ? baseRaw : `https://${baseRaw}`;
    const parsed = new URL(withScheme);
    let basePath = parsed.pathname.replace(/\/+$/, '');
    if (!/\/chat\/completions$/.test(basePath)) basePath += '/chat/completions';
    parsed.pathname = basePath;
    url = parsed.toString();
  } catch (error) {
    return { success: false, errorCode: 'invalidBaseUrl' };
  }

  const model = modelRaw.includes(':') ? modelRaw.split(':').slice(1).join(':') : modelRaw;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 25000);

  try {
    const response = await net.fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${apiKey}`,
      },
      body: JSON.stringify({
        model,
        messages: [{ role: 'user', content: 'Reply with exactly: OK' }],
        max_tokens: 8,
        stream: false,
      }),
      signal: controller.signal,
    });

    const text = await response.text();
    if (!response.ok) {
      return {
        success: false,
        message: `HTTP ${response.status}: ${text.slice(0, 220)}`,
      };
    }

    let data = null;
    try {
      data = JSON.parse(text);
    } catch (error) {
      return { success: false, errorCode: 'invalidResponse' };
    }

    if (data && data.error) {
      const message = data.error.message || JSON.stringify(data.error).slice(0, 220);
      return { success: false, message };
    }

    if (!data || !Array.isArray(data.choices) || data.choices.length === 0) {
      return { success: false, errorCode: 'emptyResponse' };
    }

    return { success: true };
  } catch (error) {
    if (error.name === 'AbortError') return { success: false, errorCode: 'timeout' };
    return { success: false, message: error.message };
  } finally {
    clearTimeout(timer);
  }
});

ipcMain.handle('installer:save-model', async (event, payload) => {
  const apiKey = (payload && payload.apiKey ? String(payload.apiKey) : '').trim();
  const modelRaw = (payload && payload.model ? String(payload.model) : '').trim();
  const baseRaw = (payload && payload.baseUrl ? String(payload.baseUrl) : '').trim();

  if (!apiKey || !modelRaw || !baseRaw) return { ok: false, errorCode: 'missing' };

  const model = modelRaw.includes(':') ? modelRaw.split(':').slice(1).join(':') : modelRaw;

  try {
    const dir = path.join(os.homedir(), '.purrcat');
    await fsp.mkdir(dir, { recursive: true });
    const file = path.join(dir, 'model.json');

    let existing = {};
    try {
      existing = JSON.parse(await fsp.readFile(file, 'utf8'));
    } catch (error) {
      existing = {};
    }

    const models = Array.isArray(existing.models) ? existing.models.slice() : [];
    const entry = {
      sdk: 'openai',
      model,
      api_keys: [apiKey],
      base_url: baseRaw,
      rpm: 60,
      tpm: 1000000,
      concurrency: 3,
      max_token: 500000,
      vision: true,
    };
    if (models.length) {
      const first = models[0] && typeof models[0] === 'object' ? models[0] : {};
      models[0] = { ...first, ...entry, id: first.id || 'm_default', sdk: first.sdk || 'openai' };
    } else {
      models.push({ ...entry, id: 'm_default' });
    }

    const next = {
      ...existing,
      main: typeof existing.main === 'string' && existing.main ? existing.main : models[0].id,
      vision: typeof existing.vision === 'string' && existing.vision ? existing.vision : models[0].id,
      models,
    };

    await fsp.writeFile(file, JSON.stringify(next, null, 2), 'utf8');
    return { ok: true, key: models[0].id };
  } catch (error) {
    return { ok: false, message: error.message };
  }
});

ipcMain.handle('installer:check-deps', async (event, installDir) => {
  deployLines = [];
  const result = await runBackend(installDir, ['--check-deps']);
  const depsEvent = (result.events || []).find((item) => item && item.type === 'deps');
  if (!depsEvent) {
    return { ok: false, errorCode: 'checkFailed' };
  }
  return { ok: true, items: depsEvent.items || {} };
});

ipcMain.handle('installer:deploy', async (event, payload) => {
  if (deployProcess) return { ok: false, errorCode: 'busy' };
  const installDir = payload && payload.installDir;
  const item = payload && payload.item;
  if (!installDir || !item) return { ok: false, errorCode: 'missingItem' };
  deployItem = item;
  deployLines = [];
  sendEvent({ type: 'deploy-start', item });
  const result = await runBackend(installDir, ['--deploy', item], (line) => {
    sendEvent({ type: 'deploy-log', item, line });
  });
  const done = (result.events || []).find((entry) => entry && entry.type === 'done');
  const ok = !!(done && done.ok);
  sendEvent({ type: 'deploy-done', item, ok });
  deployItem = null;
  return { ok, errorCode: ok ? '' : 'deployFailed' };
});

ipcMain.handle('installer:stop-deploy', async () => {
  stopDeploy();
  return { ok: true };
});

ipcMain.handle('installer:launch', async (event, installDir) => {
  const exe = path.join(normalizeInputPath(installDir), APP_EXE);
  if (!fs.existsSync(exe)) return { ok: false };
  try {
    const child = spawn(exe, [], { detached: true, stdio: 'ignore', windowsHide: false });
    child.unref();
    return { ok: true };
  } catch (error) {
    return { ok: false, message: error.message };
  }
});

ipcMain.handle('installer:open-path', async (event, target) => {
  const normalized = normalizeInputPath(target);
  if (!normalized) return { ok: false };
  const error = await shell.openPath(normalized);
  return { ok: !error, message: error || '' };
});

ipcMain.on('installer:minimize', () => {
  if (mainWindow) mainWindow.minimize();
});

ipcMain.on('installer:close', () => {
  stopExtract();
  stopDeploy();
  if (mainWindow) mainWindow.close();
});

function parseSmokeArgs() {
  const argv = process.argv.slice(1);
  const index = argv.indexOf('--smoke-install');
  if (index < 0) return null;
  const installPath = argv[index + 1];
  if (!installPath) return null;
  const dataIndex = argv.indexOf('--data-root');
  return {
    installPath,
    dataRoot: dataIndex >= 0 && argv[dataIndex + 1] ? argv[dataIndex + 1] : `${installPath}_data`,
    desktopShortcut: false,
    startMenu: false,
  };
}

const SMOKE_PAYLOAD = parseSmokeArgs();

app.whenReady().then(async () => {
  if (SMOKE_PAYLOAD) {
    const result = await installTo(SMOKE_PAYLOAD);
    try {
      fs.writeFileSync(`${SMOKE_PAYLOAD.installPath}.smoke.json`, JSON.stringify(result));
    } catch (error) {
      // 结果文件仅用于构建验证，写失败不影响退出码
    }
    console.log(`@@SMOKE${JSON.stringify(result)}`);
    app.exit(result && result.ok ? 0 : 1);
    return;
  }
  createWindow();
});

app.on('window-all-closed', () => {
  stopExtract();
  stopDeploy();
  app.quit();
});

app.on('before-quit', () => {
  stopExtract();
  stopDeploy();
});
