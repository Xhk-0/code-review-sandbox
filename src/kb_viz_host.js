/**
 * dsh-kb-viz — host half.
 *
 * Spawns the reviewed Python modules (kb_viz_data.py for the read-only KB
 * snapshot, kb_viz_parts.py for the installable part library, kb_viz_devour.py
 * for the devour workspace). Never emits note body text, credentials, or
 * business data from the snapshot. Devour actions only search public metadata
 * / dissect plugins and write to the plugin's isolated data directory (ledger,
 * cache, staging); they never edit production code or the knowledge base.
 */
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { homedir } from 'node:os';
import Schema from '@deepseek-ai/schemastery';
import { defineTool } from '@deepseek-ai/dsh-tools';
import { apply as applyWikiNotes } from '../vendor/wiki-notes/lib/index.js';

const execFileAsync = promisify(execFile);
const pluginDir = dirname(dirname(fileURLToPath(import.meta.url)));
const analyzer = join(pluginDir, 'kb_viz_data.py');
const devourCli = join(pluginDir, 'kb_viz_devour.py');
const partsCli = join(pluginDir, 'kb_viz_parts.py');
const memoryCli = join(pluginDir, 'kb_viz_memory.py');
const ROUTE = '/plugins/dsh-kb-viz';
const DEVOUR_ACTIONS = new Set(['search', 'fetch', 'dissect', 'plan', 'record', 'ledger', 'summary', 'kb-draft']);
const PARTS_ACTIONS = new Set(['list', 'install', 'enable', 'disable', 'remove']);
const MEMORY_ACTIONS = new Set(['status', 'verify', 'rules-list', 'scene-list', 'memory-list', 'board', 'backups', 'bus-list']);

export const name = 'dsh-kb-viz';
export const inject = ['webServer', 'tools', 'systemPrompt', 'sessions'];
export const Config = Schema.object({
  root: Schema.string().default('C:\\Users\\HONORpro\\Desktop\\知识库'),
  python: Schema.string().default('python'),
  cacheMs: Schema.number().min(1000).max(600000).default(30000),
  maxNodes: Schema.number().min(10).max(500).default(120),
  maxEdges: Schema.number().min(10).max(2000).default(400),
  ghCommand: Schema.string().default('gh'),
  ghProxy: Schema.string().default(''),
  pluginsRoot: Schema.string().default(''),
  dataDir: Schema.string().default(''),
  memoryRoot: Schema.string().default(''),
});

function pythonEnv() {
  const env = {};
  for (const key of ['PATH', 'SYSTEMROOT', 'PATHEXT', 'USERPROFILE', 'HOME', 'APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP', 'GH_CONFIG_DIR', 'COMSPEC']) {
    if (process.env[key]) env[key] = process.env[key];
  }
  env.PYTHONIOENCODING = 'utf-8';
  return env;
}

function readBody(req, limit = 64 * 1024) {
  return new Promise((resolve, reject) => {
    let size = 0;
    let tooLarge = false;
    const chunks = [];
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > limit) {
        tooLarge = true;
        chunks.length = 0;
        return;
      }
      if (!tooLarge) chunks.push(chunk);
    });
    req.on('end', () => {
      if (tooLarge) return reject(new Error('request body too large'));
      const text = Buffer.concat(chunks).toString('utf8').trim();
      if (text === '') return resolve(null);
      try { resolve(JSON.parse(text)); } catch { resolve(undefined); }
    });
    req.on('error', reject);
  });
}

function blockedOrigin(req) {
  const origin = req?.headers?.origin;
  if (typeof origin !== 'string' || origin === '') return false;
  if (origin === 'null') return false;
  try {
    const host = new URL(origin).hostname;
    return !(host === '127.0.0.1' || host === 'localhost' || host === '::1' || host === '[::1]');
  } catch { return true; }
}

export async function apply(ctx, config = {}) {
  const cfg = Config(config);
  // The former standalone dsh-wiki-notes capability is vendored under
  // vendor/wiki-notes and activated by this same plugin. Its root is stored in
  // vendor/wiki-notes/wiki-notes.config.json so its own settings page can keep
  // changing the library root; our graph root still comes from Config.root.
  const wikiConfig = Object.assign({}, config);
  delete wikiConfig.root;
  try {
    applyWikiNotes(ctx, wikiConfig);
  } catch (error) {
    ctx.logger?.error?.('[dsh-kb-viz] vendored wiki-notes module failed: ' + (error?.message || error));
  }
  const dataDir = cfg.dataDir || join(homedir(), '.dsh', 'kb-viz-evolution');
  const memoryRoot = cfg.memoryRoot || join(cfg.root, '高价值', '画像', '记忆系统');
  const defaultPluginsRoot = cfg.pluginsRoot || join(
    process.env.DSH_PROFILE_DIR || join(homedir(), '.dsh', 'profiles', process.env.DSH_PROFILE || 'desktop'),
    'node_modules',
  );
  let cached = null;
  let cachedAt = 0;
  let inflight = null;

  const snapshot = async (force = false) => {
    if (!force && cached && Date.now() - cachedAt < cfg.cacheMs) return cached;
    if (inflight) return inflight;
    inflight = (async () => {
      try {
        const { stdout } = await execFileAsync(cfg.python, [
          analyzer,
          '--root', cfg.root,
          '--max-nodes', String(cfg.maxNodes),
          '--max-edges', String(cfg.maxEdges),
        ], {
          cwd: pluginDir,
          timeout: 20000,
          maxBuffer: 8 * 1024 * 1024,
          windowsHide: true,
          env: pythonEnv(),
        });
        cached = JSON.parse(stdout);
        cachedAt = Date.now();
        return cached;
      } finally {
        inflight = null;
      }
    })();
    return inflight;
  };

  const devour = async (args) => {
    let stdout = '';
    try {
      ({ stdout } = await execFileAsync(cfg.python, [devourCli, ...args], {
        cwd: pluginDir,
        timeout: 180000,
        maxBuffer: 16 * 1024 * 1024,
        windowsHide: true,
        env: pythonEnv(),
      }));
    } catch (err) {
      let message = String(err?.message || err);
      try {
        const parsed = JSON.parse(String(err?.stdout || ''));
        if (parsed?.error) message = String(parsed.error);
      } catch { /* keep exec error */ }
      throw new Error(message);
    }
    const payload = JSON.parse(stdout);
    if (payload && payload.error) throw new Error(String(payload.error));
    return payload;
  };

  const devourArgs = (input) => {
    const payload = input && typeof input === 'object' ? input : {};
    const action = String(payload.action || 'summary');
    if (!DEVOUR_ACTIONS.has(action)) throw new Error('unknown action');
    const str = (value) => (value === undefined || value === null ? '' : String(value));
    const args = [action, '--data-dir', dataDir];
    if (action === 'search') {
      args.push('--provider', payload.provider === 'local' ? 'local' : 'github');
      args.push('--query', str(payload.query));
      args.push('--limit', String(Math.max(1, Math.min(25, Number(payload.limit) || 10))));
      args.push('--gh', cfg.ghCommand);
      args.push('--gh-proxy', cfg.ghProxy);
      args.push('--plugins-root', defaultPluginsRoot);
    } else if (action === 'fetch') {
      if (!str(payload.repo)) throw new Error('repo is required');
      args.push('--repo', str(payload.repo), '--gh', cfg.ghCommand, '--gh-proxy', cfg.ghProxy);
    } else if (action === 'dissect' || action === 'plan') {
      if (str(payload.target)) args.push('--target', str(payload.target));
      else if (str(payload.repo)) args.push('--repo', str(payload.repo));
      else throw new Error('target or repo is required');
      args.push('--gh', cfg.ghCommand);
      args.push('--gh-proxy', cfg.ghProxy);
      args.push('--focus', str(payload.focus));
      if (action === 'plan') {
        const parts = Array.isArray(payload.parts) ? payload.parts.map(String) : str(payload.parts).split(',');
        args.push('--parts', parts.map((part) => part.trim()).filter(Boolean).slice(0, 40).join(','));
      }
    } else if (action === 'record') {
      if (!str(payload.kind)) throw new Error('kind is required');
      args.push('--kind', str(payload.kind));
      args.push('--subject', str(payload.subject || payload.kind));
      args.push('--summary', str(payload.summary));
      args.push('--outcome', str(payload.outcome || 'info'));
      args.push('--lesson', str(payload.lesson));
    } else if (action === 'ledger') {
      args.push('--limit', String(Math.max(0, Math.min(500, Number(payload.limit) || 0))));
    } else if (action === 'kb-draft') {
      args.push('--limit', '20');
    }
    return args;
  };

  const parts = async (args) => {
    let stdout = '';
    try {
      ({ stdout } = await execFileAsync(cfg.python, [partsCli, ...args], {
        cwd: pluginDir,
        timeout: 30000,
        maxBuffer: 8 * 1024 * 1024,
        windowsHide: true,
        env: pythonEnv(),
      }));
    } catch (err) {
      let message = String(err?.message || err);
      try {
        const parsed = JSON.parse(String(err?.stdout || ''));
        if (parsed?.error) message = String(parsed.error);
      } catch { /* keep exec error */ }
      throw new Error(message);
    }
    return JSON.parse(stdout);
  };

  const partsArgs = (input) => {
    const payload = input && typeof input === 'object' ? input : {};
    const action = String(payload.action || 'list');
    if (!PARTS_ACTIONS.has(action)) throw new Error('unknown parts action');
    const str = (value) => (value === undefined || value === null ? '' : String(value));
    const args = [action, '--data-dir', dataDir];
    if (action === 'list') {
      if (str(payload.category)) args.push('--category', str(payload.category));
      if (str(payload.query)) args.push('--query', str(payload.query));
    } else {
      if (!str(payload.id)) throw new Error('id is required');
      args.push('--id', str(payload.id));
      const cascade = payload.cascade === true || payload.cascade === 'true' || payload.cascade === '1';
      if (cascade) args.push('--cascade');
    }
    return args;
  };

  const memory = async (args) => {
    let stdout = '';
    try {
      ({ stdout } = await execFileAsync(cfg.python, [memoryCli, ...args], {
        cwd: pluginDir,
        timeout: 30000,
        maxBuffer: 16 * 1024 * 1024,
        windowsHide: true,
        env: pythonEnv(),
      }));
    } catch (err) {
      let payload = null;
      try { payload = JSON.parse(String(err?.stdout || '')); } catch { payload = null; }
      if (payload && typeof payload === 'object') {
        if (payload.action) return payload;
        if (payload.error) throw new Error(String(payload.message || payload.error));
      }
      throw new Error(String(err?.message || err));
    }
    return JSON.parse(stdout);
  };

  const memoryArgs = (input) => {
    const payload = input && typeof input === 'object' ? input : {};
    const action = String(payload.action || 'status');
    if (!MEMORY_ACTIONS.has(action)) throw new Error('unknown memory action');
    const args = [action, '--root', memoryRoot];
    if (action === 'memory-list') {
      const scene = String(payload.scene || '').trim();
      if (!scene) throw new Error('scene is required');
      args.push('--scene', scene);
      if (payload.status) args.push('--status', String(payload.status));
      if (payload.include_history === true) args.push('--include-history');
    }
    if (action === 'bus-list') {
      const limit = Number(payload.limit || 0);
      if (Number.isFinite(limit) && limit > 0) args.push('--limit', String(Math.floor(limit)));
    }
    return args;
  };

  const webServer = ctx.get?.('webServer');
  if (webServer?.register) {
    const off = webServer.register({
      kind: 'prefix',
      path: ROUTE,
      handler: async (req, res) => {
        const parsedUrl = new URL(String(req?.url || '/'), 'http://127.0.0.1');
        const url = parsedUrl.pathname;
        const write = (code, obj) => {
          res.writeHead?.(code, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
          res.end?.(JSON.stringify(obj));
          return true;
        };
        if (url === `${ROUTE}/snapshot`) {
          const method = String(req?.method || 'GET').toUpperCase();
          if (method !== 'GET' && method !== 'HEAD') return write(405, { error: 'method_not_allowed' });
          try {
            return write(200, await snapshot(parsedUrl.searchParams.get('refresh') === '1'));
          } catch (err) {
            return write(500, { error: String(err?.message || err) });
          }
        }
        if (url === `${ROUTE}/devour`) {
          const method = String(req?.method || 'GET').toUpperCase();
          if (method !== 'GET' && method !== 'POST') return write(405, { error: 'method_not_allowed' });
          if (method === 'POST' && blockedOrigin(req)) return write(403, { error: 'cross-origin request rejected' });
          let payload = {};
          if (method === 'POST') {
            let body;
            try { body = await readBody(req); } catch (err) { return write(413, { error: String(err?.message || err) }); }
            if (body === undefined || body === null || typeof body !== 'object') return write(400, { error: 'invalid json body' });
            payload = body;
          } else {
            for (const [key, value] of parsedUrl.searchParams.entries()) payload[key] = value;
          }
          try {
            return write(200, await devour(devourArgs(payload)));
          } catch (err) {
            const message = String(err?.message || err);
            const clientError = /^(unknown action|target or repo is required|repo is required|kind is required)$/.test(message);
            return write(clientError ? 400 : 500, { error: message });
          }
        }
        if (url === `${ROUTE}/parts`) {
          const method = String(req?.method || 'GET').toUpperCase();
          if (method !== 'GET' && method !== 'POST') return write(405, { error: 'method_not_allowed' });
          if (method === 'POST' && blockedOrigin(req)) return write(403, { error: 'cross-origin request rejected' });
          let payload = {};
          if (method === 'POST') {
            let body;
            try { body = await readBody(req); } catch (err) { return write(413, { error: String(err?.message || err) }); }
            if (body === undefined || body === null || typeof body !== 'object') return write(400, { error: 'invalid json body' });
            payload = body;
          } else {
            for (const [key, value] of parsedUrl.searchParams.entries()) payload[key] = value;
          }
          try {
            return write(200, await parts(partsArgs(payload)));
          } catch (err) {
            const message = String(err?.message || err);
            const clientError = /^(unknown parts action|id is required)$/.test(message);
            return write(clientError ? 400 : 500, { error: message });
          }
        }
        return false;
      },
    });
    if (typeof off === 'function') ctx.effect(() => off, 'dsh-kb-viz:route');
  }

  const tools = ctx.tools ?? ctx.get?.('tools');
  if (tools?.register) {
    const off = tools.register(defineTool({
      name: 'kb_viz',
      description: '只读知识库可视化快照：status/overview/health，返回页面规模、目录与标签分布、双链与红链、索引覆盖与孤儿页统计，不含正文或凭据。',
      parameters: {
        action: { type: 'string', description: 'status | overview | health；缺省 status', enum: ['status', 'overview', 'health'] },
      },
      output: {
        schema: { type: 'string' },
        render: (_args, value) => [{ type: 'text', text: typeof value === 'string' ? value : JSON.stringify(value) }],
      },
      execute: async ({ action = 'status' } = {}) => {
        const snap = await snapshot();
        if (action === 'overview') return JSON.stringify({ stats: snap.stats, nodes: snap.nodes.slice(0, 20), edges: snap.edges.slice(0, 40) }, null, 2);
        if (action === 'health') return JSON.stringify(snap.health, null, 2);
        return JSON.stringify({ stats: snap.stats, nodes: snap.nodes.length, edges: snap.edges.length, root: snap.root }, null, 2);
      },
    }));
    if (typeof off === 'function') ctx.effect(() => off, 'dsh-kb-viz:tool');
  }

  if (tools?.register) {
    const off = tools.register(defineTool({
      name: 'kb_viz_devour',
      description: '吞噬进化工作台：search（GitHub 或本地插件库按关键词/功能搜索）、fetch（把公开仓库文本抓入隔离缓存）、dissect（只读拆解插件的工具/路由/客户端槽位/配置零件）、plan（生成复刻计划与证据摘录，仅写隔离 staging，不改生产代码）、record（记录复刻结果与经验）、ledger/summary（进化账本与经验）、kb-draft（生成知识库草案供 WorkBuddy 编译）。不直接修改生产代码或知识库。',
      parameters: {
        action: { type: 'string', enum: ['search', 'fetch', 'dissect', 'plan', 'record', 'ledger', 'summary', 'kb-draft'], description: '动作' },
        provider: { type: 'string', description: 'search 来源：github | local' },
        query: { type: 'string', description: 'search 关键词或功能描述' },
        repo: { type: 'string', description: 'GitHub owner/name（fetch/dissect/plan 可用）' },
        target: { type: 'string', description: '本地插件目录（dissect/plan 可用）' },
        focus: { type: 'string', description: '拆解/选件的关键词或零件 id' },
        parts: { type: 'string', description: 'plan 选中的零件 id，逗号分隔' },
        kind: { type: 'string', description: 'record 事件类型，如 apply/rollback/lesson' },
        subject: { type: 'string', description: 'record 对象' },
        outcome: { type: 'string', description: 'record 结果：info/success/failed/planned' },
        lesson: { type: 'string', description: 'record 经验' },
        summary: { type: 'string', description: 'record 摘要' },
        limit: { type: 'number', description: 'ledger 返回条数' },
      },
      output: {
        schema: { type: 'string' },
        render: (_args, value) => [{ type: 'text', text: typeof value === 'string' ? value : JSON.stringify(value) }],
      },
      execute: async (input = {}) => {
        const payload = { ...input };
        if (payload.action === 'record' && !payload.subject) payload.subject = String(payload.kind || 'record');
        const result = await devour(devourArgs(payload));
        return JSON.stringify(result, null, 2);
      },
    }));
    if (typeof off === 'function') ctx.effect(() => off, 'dsh-kb-viz:devour-tool');
  }

  if (tools?.register) {
    const off = tools.register(defineTool({
      name: 'kb_viz_parts',
      description: '零件库管理：list（按分类 / 关键词浏览零件名称、说明、依赖与安装状态）、install（按 id 安装，自动补齐依赖；重复安装、版本不兼容、依赖不足或冲突会阻止并给出处理建议）、enable、disable（检查启用中的依赖方，cascade 可级联停用）、remove（检查被其他零件依赖的影响，cascade 可级联移除，并清理该零件的独立数据目录）。零件与启用状态保存在插件隔离数据目录。',
      parameters: {
        action: { type: 'string', enum: ['list', 'install', 'enable', 'disable', 'remove'], description: '动作；缺省 list' },
        id: { type: 'string', description: '零件唯一 id（install/enable/disable/remove 必填）' },
        category: { type: 'string', description: 'list 分类筛选' },
        query: { type: 'string', description: 'list 关键词检索' },
        cascade: { type: 'boolean', description: 'disable/remove 时是否连同依赖方级联处理' },
      },
      output: {
        schema: { type: 'string' },
        render: (_args, value) => [{ type: 'text', text: typeof value === 'string' ? value : JSON.stringify(value) }],
      },
      execute: async (input = {}) => {
        const payload = { ...input };
        if (payload.action === undefined) payload.action = 'list';
        return JSON.stringify(await parts(partsArgs(payload)), null, 2);
      },
    }));
    if (typeof off === 'function') ctx.effect(() => off, 'dsh-kb-viz:parts-tool');
  }

  if (tools?.register) {
    const off = tools.register(defineTool({
      name: 'kb_memory',
      description: '四层记忆系统只读查看（01 规则 / 02 场景 / 03 共享看板 / 04 归档备份）：status（各层计数与最近备份）、verify（结构与场景隔离检查）、rules-list、scene-list、memory-list（需 scene，默认仅 active，默认按 WorkBuddy 角色做 ACL 过滤）、board（待办总览 / 文档台账 / 体检结果，按 ACL 过滤）、bus-list（共享总线上发给 WorkBuddy 的消息）、backups（备份清单）。写入、归档、备份与恢复由 WorkBuddy 通过 kb_viz_memory.py CLI 执行，插件不开放写入动作。',
      parameters: {
        action: { type: 'string', enum: ['status', 'verify', 'rules-list', 'scene-list', 'memory-list', 'board', 'backups', 'bus-list'], description: '动作；缺省 status' },
        scene: { type: 'string', description: 'memory-list 必填的场景 id' },
        status: { type: 'string', description: 'memory-list 可按记忆状态过滤' },
        include_history: { type: 'boolean', description: 'memory-list：仅在用户明确要求查看历史时设为 true（含 superseded / revoked / stale / archived）' },
        limit: { type: 'number', description: 'bus-list：最多返回多少条最近消息' },
      },
      output: {
        schema: { type: 'string' },
        render: (_args, value) => [{ type: 'text', text: typeof value === 'string' ? value : JSON.stringify(value) }],
      },
      execute: async (input = {}) => {
        const payload = { ...input };
        if (payload.action === undefined) payload.action = 'status';
        return JSON.stringify(await memory(memoryArgs(payload)), null, 2);
      },
    }));
    if (typeof off === 'function') ctx.effect(() => off, 'dsh-kb-viz:memory-tool');
  }

  ctx.logger?.info?.('[dsh-kb-viz] ready root=' + cfg.root + ' devourData=' + dataDir + ' memoryRoot=' + memoryRoot);
}
