/* dsh-kb-viz — browser half: read-only knowledge-base visualization with Obsidian links */
window.__ModuleLoader__.load({ id: 'dsh-kb-viz', factory: function (require) {
  const React = require('react');
  const { useState, useEffect, useRef } = React;
  const h = React.createElement;
  const API = '/plugins/dsh-kb-viz/snapshot';
  const PANEL_ID = 'dsh-kb-viz';

  function obsidianUri(root, relPath) {
    if (!root || !relPath) return null;
    const normalized = String(relPath).replace(/\\/g, '/');
    const parts = normalized.split('/').filter(Boolean);
    if (!parts.length || parts.length > 16 || parts.some(p => p === '.' || p === '..')) return null;
    if (normalized.startsWith('/') || /[:]/.test(parts[0])) return null;
    const full = [String(root).replace(/[\\/]+$/, '').replace(/\//g, '\\')].concat(parts).join('\\');
    return 'obsidian://open?path=' + encodeURIComponent(full);
  }

  function NoteLink({ root, path, label }) {
    const uri = obsidianUri(root, path);
    if (!uri) return h('span', null, label || path);
    return h('a', {
      href: uri,
      title: '在 Obsidian 中打开 ' + path,
      style: { color: '#4b8fff', textDecoration: 'none', cursor: 'pointer' },
    }, label || path);
  }

  function Icon({ size = 16 }) {
    return h('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.5, 'aria-hidden': true },
      h('circle', { cx: 5, cy: 6, r: 2 }), h('circle', { cx: 19, cy: 7, r: 2 }), h('circle', { cx: 12, cy: 18, r: 2 }),
      h('line', { x1: 6.8, y1: 6.8, x2: 17.2, y2: 7 }), h('line', { x1: 6, y1: 7.7, x2: 11, y2: 16.5 }),
      h('line', { x1: 18, y1: 8.6, x2: 13, y2: 16.5 }));
  }

  function BarRows({ data, color }) {
    const entries = Object.entries(data || {}).slice(0, 10);
    const max = Math.max(1, ...entries.map(([, v]) => v));
    return h('div', null, entries.map(([k, v]) => h('div', { key: k, style: { marginBottom: 6, fontSize: 12 } },
      h('div', { style: { display: 'flex', justifyContent: 'space-between', marginBottom: 2 } }, h('span', null, k), h('span', { style: { opacity: 0.7 } }, v)),
      h('div', { style: { height: 5, background: 'rgba(127,127,127,0.15)', borderRadius: 3 } },
        h('div', { style: { width: (100 * v / max) + '%', height: '100%', background: color || '#4b8fff', borderRadius: 3 } })))));
  }

  function GraphView({ snap }) {
    const root = snap?.root;
    const nodes = (snap?.nodes || []).slice(0, 60);
    const edges = (snap?.edges || []).slice(0, 160);
    const [selected, setSelected] = useState(null);
    if (!nodes.length) return h('div', { style: { fontSize: 12, opacity: 0.7 } }, '暂无可绘制节点');
    const W = 720, H = 460, R = 150;
    const pos = {};
    nodes.forEach((n, i) => {
      const angle = (2 * Math.PI * i) / nodes.length - Math.PI / 2;
      const ring = i % 3 === 0 ? 0.62 : 1;
      pos[n.path] = { x: W / 2 + Math.cos(angle) * R * ring, y: H / 2 + Math.sin(angle) * R * ring };
    });
    return h('div', { style: { overflow: 'auto' } },
      h('svg', { width: W, height: H, style: { background: 'rgba(127,127,127,0.06)', borderRadius: 8 } },
        edges.map((e, i) => pos[e.from] && pos[e.to] ? h('line', {
          key: i, x1: pos[e.from].x, y1: pos[e.from].y, x2: pos[e.to].x, y2: pos[e.to].y,
          stroke: 'rgba(127,127,127,0.35)', strokeWidth: 1,
        }) : null),
        nodes.map((n) => h('circle', {
          key: n.path, cx: pos[n.path].x, cy: pos[n.path].y,
          r: Math.min(7, 3 + Math.sqrt((n.in || 0) + (n.out || 0))),
          fill: n.type === 'concept' ? '#4b8fff' : n.type === 'source' ? '#39b98a' : '#e0a13a',
          style: { cursor: 'pointer' },
          onClick: () => setSelected(n),
        })),
        nodes.map((n) => h('text', {
          key: 't-' + n.path, x: pos[n.path].x + 6, y: pos[n.path].y + 3, fontSize: 9, fill: 'currentColor',
        }, n.name.slice(0, 18)))),
      h('div', { style: { fontSize: 11, opacity: 0.7, marginTop: 8 } },
        '节点 ' + nodes.length + ' · 边 ' + edges.length + ' · 蓝=概念 / 绿=来源 / 橙=其他 · 点圆点查看并打开笔记'),
      selected ? h('div', { style: { marginTop: 10, padding: 10, border: '1px solid rgba(127,127,127,0.3)', borderRadius: 8, fontSize: 12 } },
        h('div', { style: { fontWeight: 600, marginBottom: 4 } }, selected.title || selected.name),
        h('div', { style: { marginBottom: 4 } }, '类型：' + selected.type + ' · 出链 ' + selected.out + ' · 入链 ' + selected.in),
        h('NoteLink', { root, path: selected.path })) : null);
  }

  function HealthView({ snap }) {
    const root = snap?.root;
    const health = snap?.health || {};
    const section = (title, rows, render) => h('div', { style: { marginBottom: 14 } },
      h('div', { style: { fontWeight: 600, marginBottom: 6 } }, title + ' (' + rows.length + ')'),
      rows.slice(0, 30).map((r, i) => h('div', { key: i, style: { fontSize: 11, opacity: 0.85, marginBottom: 3 } }, render(r))));
    return h('div', null,
      section('红链', health.red_links || [], (r) => h('span', null,
        h('NoteLink', { root, path: r.from }), ' → [[' + r.target + ']]')),
      section('重名页', health.duplicates || [], (r) => h('span', null,
        r.name + ' × ' + r.paths.length + '：',
        r.paths.map((p, i) => h('span', { key: i }, i ? '、' : '', h('NoteLink', { root, path: p, label: p }))))),
      section('未进 index.md', health.index_missing || [], (r) => h('NoteLink', { root, path: r })),
      section('孤儿页', health.orphans || [], (r) => h('NoteLink', { root, path: r })));
  }

  const DEVOUR_API = '/plugins/dsh-kb-viz/devour';

  function devourFetch(url, options) {
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), 60000) : null;
    return fetch(url, Object.assign({ cache: 'no-store' }, options || {}, ctrl ? { signal: ctrl.signal } : {}))
      .then(r => r.json().catch(() => ({})).then(j => {
        if (!r.ok) throw new Error((j && j.error) || ('HTTP ' + r.status));
        return j;
      }))
      .finally(() => { if (timer) clearTimeout(timer); });
  }
  function devourGet(qs) { return devourFetch(DEVOUR_API + '?' + qs); }
  function devourPost(payload) {
    return devourFetch(DEVOUR_API, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload) });
  }

  const PARTS_API = '/plugins/dsh-kb-viz/parts';
  function partsGet(qs) { return devourFetch(PARTS_API + '?' + qs); }
  function partsPost(payload) {
    return devourFetch(PARTS_API, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload) });
  }

  function PartsTab({ onChanged }) {
    const [data, setData] = useState(null);
    const [category, setCategory] = useState('');
    const [query, setQuery] = useState('');
    const [busy, setBusy] = useState('');
    const [error, setError] = useState('');
    const [notice, setNotice] = useState('');
    const [cascade, setCascade] = useState(null);
    const alive = useRef(true);

    const load = (cat, q) => partsGet(
      'action=list&category=' + encodeURIComponent(cat || '') + '&query=' + encodeURIComponent(q || ''),
    ).then(j => { if (alive.current) setData(j); return j; });

    useEffect(() => {
      alive.current = true;
      load('', '').catch(e => { if (alive.current) setError(String(e?.message || e)); });
      return () => { alive.current = false; };
    }, []);

    const applyFilter = (cat, q) => {
      setError(''); setNotice(''); setCascade(null);
      load(cat, q).catch(e => { if (alive.current) setError(String(e?.message || e)); });
    };

    const doAction = (action, part, cascadeFlag) => {
      const label = action + ':' + part.id;
      setBusy(label); setError(''); setNotice(''); setCascade(null);
      return partsPost({ action, id: part.id, cascade: !!cascadeFlag }).then(j => {
        if (!j || j.ok === false) {
          if (alive.current) {
            setError((j && (j.message || j.error)) || '操作失败');
            if (j && j.dependents && j.dependents.length) {
              setCascade({ id: part.id, name: part.name, action, dependents: j.dependents, suggestion: j.suggestion || '' });
            }
          }
          return;
        }
        if (alive.current) {
          if (action === 'install') {
            const extra = (j.auto_dependencies || []).length ? '（自动安装依赖：' + j.auto_dependencies.join('、') + '）' : '';
            setNotice('已安装 ' + part.name + extra);
          } else if (action === 'remove') {
            setNotice('已移除：' + (j.removed || [part.id]).join('、'));
          } else if (action === 'disable') {
            setNotice('已停用：' + (j.disabled || [part.id]).join('、'));
          } else if (action === 'enable') {
            setNotice('已启用 ' + part.name);
          }
          load(category, query).catch(() => {});
          if (onChanged) onChanged();
        }
      }).catch(e => { if (alive.current) setError(String(e?.message || e)); })
        .finally(() => { if (alive.current) setBusy(''); });
    };

    const parts = (data && data.parts) || [];
    const categories = (data && data.categories) || [];
    const chip = (text, key, color) => h('span', {
      key,
      style: { padding: '2px 7px', borderRadius: 10, fontSize: 11, border: '1px solid ' + (color || 'rgba(127,127,127,0.35)'), color: color || 'inherit' },
    }, text);
    const btn = (label, onClick, disabled, danger) => h('button', {
      onClick, disabled: !!disabled || !!busy,
      style: { padding: '4px 10px', borderRadius: 6, cursor: 'pointer', border: '1px solid ' + (danger ? '#e06060' : 'currentColor'), color: danger ? '#e06060' : 'inherit', background: 'transparent' },
    }, label);
    const statusChip = (part) => part.locked
      ? chip('核心 · 锁定', null, '#e0a13a')
      : part.installed
        ? (part.enabled ? chip('已启用', null, '#39b98a') : chip('已停用', null, '#9aa0a6'))
        : chip('未安装', null, '#7a7a7a');
    const dependencyText = (dep) => dep.name + ' (' + dep.id + ') ' + (dep.constraint || '*') + ' · '
      + (dep.satisfied && dep.installed && dep.enabled ? '已满足' : dep.installed ? (dep.enabled ? '版本不满足' : '已停用') : '未安装');

    return h('div', null,
      h('div', { style: { fontSize: 12, opacity: 0.75, marginBottom: 10 } },
        '零件库：仅安装并启用的视图才注册页签；后端动作按零件启停按需加载。'
        + (data ? (' 已安装 ' + data.installed_count + ' 个 / 已启用 ' + data.enabled_count + ' 个 / 共 ' + data.catalog_count + ' 个零件') : ' 加载中…')),
      h('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12, alignItems: 'center' } },
        h('select', {
          value: category,
          onChange: e => { const value = e.target.value; setCategory(value); applyFilter(value, query); },
          style: { padding: '5px 8px', borderRadius: 6 },
        },
          h('option', { value: '' }, '全部分类'),
          categories.map(c => h('option', { key: c, value: c }, c))),
        h('input', {
          value: query, onChange: e => setQuery(e.target.value),
          placeholder: '关键词检索：名称 / 功能 / 依赖',
          style: { flex: 1, minWidth: 200, padding: '5px 8px', borderRadius: 6, border: '1px solid rgba(127,127,127,0.4)', background: 'transparent', color: 'inherit' },
        }),
        btn('检索', () => applyFilter(category, query), false)),
      error ? h('div', { style: { color: '#e0a13a', fontSize: 12, marginBottom: 8 } }, '提示：' + error) : null,
      notice ? h('div', { style: { color: '#39b98a', fontSize: 12, marginBottom: 8 } }, notice) : null,
      cascade ? h('div', { style: { border: '1px solid rgba(224,161,58,0.6)', borderRadius: 8, padding: 10, marginBottom: 10, fontSize: 12 } },
        h('div', null, '受影响或被依赖的零件：' + cascade.dependents.join('、')),
        cascade.suggestion ? h('div', { style: { opacity: 0.8, marginTop: 4 } }, '建议：' + cascade.suggestion) : null,
        h('button', {
          onClick: () => doAction(cascade.action, { id: cascade.id, name: cascade.name }, true),
          disabled: !!busy,
          style: { marginTop: 8, padding: '4px 10px', borderRadius: 6, cursor: 'pointer', border: '1px solid currentColor', background: 'transparent', color: 'inherit' },
        }, cascade.action === 'remove' ? '连同依赖方一起移除' : '连同依赖方一起停用')) : null,
      parts.map(part => h('div', {
        key: part.id,
        style: { border: '1px solid rgba(127,127,127,0.25)', borderRadius: 8, padding: 12, marginBottom: 10, opacity: part.installed ? 1 : 0.87 },
      },
        h('div', { style: { display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'flex-start' } },
          h('div', { style: { minWidth: 220, flex: 1 } },
            h('div', { style: { fontWeight: 600, marginBottom: 2 } },
              part.name, ' ', h('span', { style: { fontWeight: 400, opacity: 0.6, fontSize: 11 } }, part.id + ' · v' + part.version)),
            h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', margin: '4px 0 6px' } }, chip(part.category), statusChip(part))),
          h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' } },
            !part.installed ? btn('安装', () => doAction('install', part), false) : null,
            part.installed && !part.enabled ? btn('启用', () => doAction('enable', part), false) : null,
            part.installed && part.enabled && !part.locked ? btn('停用', () => doAction('disable', part), false) : null,
            part.installed && !part.locked ? btn('移除', () => doAction('remove', part), false, true) : null,
            part.locked ? h('span', { style: { fontSize: 11, opacity: 0.6 } }, '核心零件，不可移除 / 停用') : null)),
        h('div', { style: { fontSize: 12, opacity: 0.85, marginBottom: 6 } }, part.description),
        h('div', { style: { fontSize: 11, opacity: 0.75 } },
          '依赖：' + ((part.dependencies || []).length ? part.dependencies.map(dependencyText).join('；') : '无')),
        part.entry ? h('div', { style: { fontSize: 11, opacity: 0.55, marginTop: 4 } }, '实现入口：' + part.entry) : null)),
      h('div', { style: { fontSize: 11, opacity: 0.6, marginTop: 6 } },
        '状态文件：' + ((data && data.state_path) || '…') + ' · 移除会清理对应零件数据目录；共享账本与缓存不受影响。'));
  }

  function DevourTab() {
    const [provider, setProvider] = useState('github');
    const [query, setQuery] = useState('');
    const [results, setResults] = useState([]);
    const [busy, setBusy] = useState('');
    const [error, setError] = useState('');
    const [dissection, setDissection] = useState(null);
    const [selected, setSelected] = useState({});
    const [plan, setPlan] = useState(null);
    const [summary, setSummary] = useState(null);
    const [events, setEvents] = useState([]);
    const [draft, setDraft] = useState('');
    const [recKind, setRecKind] = useState('apply');
    const [recOutcome, setRecOutcome] = useState('success');
    const [recNotes, setRecNotes] = useState('');
    const alive = useRef(true);

    const loadLedger = () => devourGet('action=ledger&limit=15').then(j => {
      if (!alive.current) return;
      setSummary(j.summary || null);
      setEvents(j.events || []);
    });

    useEffect(() => {
      alive.current = true;
      loadLedger().catch(e => { if (alive.current) setError(String(e?.message || e)); });
      return () => { alive.current = false; };
    }, []);

    const run = (label, task) => {
      setBusy(label); setError('');
      return task()
        .catch(e => { if (alive.current) setError(String(e?.message || e)); })
        .finally(() => { if (alive.current) setBusy(''); });
    };

    const doSearch = () => {
      if (!query.trim()) { setError('请输入关键词或功能描述'); return; }
      run('search', () => {
        setDissection(null); setPlan(null); setDraft('');
        return devourGet('action=search&provider=' + provider + '&query=' + encodeURIComponent(query.trim()) + '&limit=10')
          .then(j => { if (alive.current) setResults(j.results || []); return loadLedger(); });
      });
    };

    const doDissect = (item) => {
      run('dissect', () => {
        setPlan(null); setDraft('');
        const payload = item.source === 'local'
          ? { action: 'dissect', target: item.path }
          : { action: 'dissect', repo: item.full_name };
        return devourPost(payload).then(j => {
          if (!alive.current) return;
          setDissection(j);
          const sel = {};
          (j.suggested_selection || []).forEach(id => { sel[id] = true; });
          setSelected(sel);
          return loadLedger();
        });
      });
    };

    const toggle = (id) => setSelected(prev => Object.assign({}, prev, { [id]: !prev[id] }));

    const doPlan = () => {
      if (!dissection) return;
      const parts = Object.keys(selected).filter(id => selected[id]);
      if (!parts.length) { setError('至少选择一个零件'); return; }
      run('plan', () => {
        setDraft('');
        return devourPost({ action: 'plan', target: dissection.target, parts: parts }).then(j => {
          if (alive.current) setPlan(j);
          return loadLedger();
        });
      });
    };

    const doRecord = () => {
      run('record', () => devourPost({
        action: 'record', kind: recKind, subject: (dissection && dissection.name) || 'manual',
        outcome: recOutcome, lesson: recNotes,
        summary: plan ? ('selected ' + ((plan.plan && plan.plan.selected) || []).length + ' part(s)') : '',
      }).then(() => { if (alive.current) setRecNotes(''); return loadLedger(); }));
    };

    const doDraft = () => run('draft', () => devourGet('action=kb-draft').then(j => {
      if (alive.current) setDraft(j.markdown || '');
    }));

    const chip = (text, key) => h('span', {
      key,
      style: { padding: '3px 8px', border: '1px solid rgba(127,127,127,0.3)', borderRadius: 6, fontSize: 11 },
    }, text);
    const button = (label, onClick, disabled) => h('button', {
      onClick, disabled: !!disabled || !!busy,
      style: { padding: '4px 10px', borderRadius: 6, cursor: 'pointer', border: '1px solid currentColor' },
    }, label);

    return h('div', null,
      h('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 10, alignItems: 'center' } },
        h('select', { value: provider, onChange: e => setProvider(e.target.value), style: { padding: '5px 8px', borderRadius: 6 } },
          h('option', { value: 'github' }, 'GitHub 插件库'),
          h('option', { value: 'local' }, '本机已装插件')),
        h('input', {
          value: query, onChange: e => setQuery(e.target.value),
          placeholder: '关键词或功能描述，如 "知识库 搜索"',
          style: { flex: 1, minWidth: 200, padding: '5px 8px', borderRadius: 6, border: '1px solid rgba(127,127,127,0.4)', background: 'transparent', color: 'inherit' },
        }),
        button(busy === 'search' ? '搜索中…' : '搜索', doSearch)),
      error ? h('div', { style: { color: '#e06060', fontSize: 12, marginBottom: 10 } }, '出错：' + error) : null,
      results.length ? h('div', { style: { marginBottom: 14, border: '1px solid rgba(127,127,127,0.25)', borderRadius: 8, padding: 10 } },
        h('div', { style: { fontWeight: 600, marginBottom: 6 } }, '候选插件 (' + results.length + ')'),
        results.map((item, i) => h('div', {
          key: (item.full_name || 'item') + i,
          style: { padding: '6px 0', borderTop: i ? '1px solid rgba(127,127,127,0.15)' : 'none', fontSize: 12 },
        },
          h('div', { style: { display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center' } },
            h('div', null,
              h('div', { style: { fontWeight: 600 } }, item.full_name),
              h('div', { style: { opacity: 0.8 } }, (item.description || '(无描述)').slice(0, 140)),
              h('div', { style: { opacity: 0.65, marginTop: 2 } },
                '★ ' + (item.stars || 0) + ' · 许可证 ' + (item.license || '未知')
                + (item.risks && item.risks.length ? ' · 风险 ' + item.risks.join(',') : ''))),
            button('拆解', () => doDissect(item), busy === 'dissect'))))) : null,
      dissection ? h('div', { style: { marginBottom: 14, border: '1px solid rgba(127,127,127,0.25)', borderRadius: 8, padding: 10 } },
        h('div', { style: { fontWeight: 600, marginBottom: 4 } },
          '拆解：' + dissection.name + (dissection.version ? '@' + dissection.version : '')),
        h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 } },
          chip('零件 ' + dissection.stats.parts), chip('工具 ' + dissection.stats.tools),
          chip('槽位 ' + dissection.stats.slots), chip('路由 ' + dissection.stats.routes),
          chip('配置 ' + dissection.stats.config), chip('许可证 ' + (dissection.license || '未知'))),
        dissection.risks && dissection.risks.length
          ? h('div', { style: { color: '#e0a13a', fontSize: 11, marginBottom: 6 } }, '风险：' + dissection.risks.join(', ')) : null,
        h('div', { style: { maxHeight: 260, overflow: 'auto', marginBottom: 8 } },
          (dissection.parts || []).map(part => h('label', {
            key: part.id, style: { display: 'block', fontSize: 11, padding: '3px 0', cursor: 'pointer' },
          },
            h('input', { type: 'checkbox', checked: !!selected[part.id], onChange: () => toggle(part.id) }),
            ' [' + part.kind + '] ' + part.name + ' — ' + part.file + ':' + part.line))),
        (dissection.parts || []).length
          ? null
          : h('div', { style: { fontSize: 11, opacity: 0.7, marginBottom: 8 } }, '未识别到工具/槽位/路由/配置零件；该仓库可能不是 DSH 插件。'),
        button(busy === 'plan' ? '生成中…' : '生成复刻计划（仅写入隔离 staging）', doPlan,
          !dissection.parts || !dissection.parts.length)) : null,
      plan ? h('div', { style: { marginBottom: 14, border: '1px solid rgba(127,127,127,0.25)', borderRadius: 8, padding: 10 } },
        h('div', { style: { fontWeight: 600, marginBottom: 4 } }, '复刻计划（未改动生产代码）'),
        (plan.plan.warnings || []).map((warning, i) => h('div', { key: i, style: { color: '#e0a13a', fontSize: 11 } }, '⚠ ' + warning)),
        h('ol', { style: { fontSize: 12, margin: '6px 0 8px', paddingLeft: 20 } },
          (plan.plan.steps || []).map(step => h('li', { key: step.id, style: { marginBottom: 3 } },
            h('b', null, step.title), '：' + step.detail))),
        h('div', { style: { fontSize: 11, opacity: 0.7 } }, 'staging：' + ((plan.staging && plan.staging.staging_dir) || '')),
        h('div', { style: { fontSize: 11, opacity: 0.7, marginTop: 6 } }, '检查项：' + (plan.plan.checks || []).join('；'))) : null,
      h('div', { style: { marginBottom: 14, border: '1px solid rgba(127,127,127,0.25)', borderRadius: 8, padding: 10 } },
        h('div', { style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 } },
          h('div', { style: { fontWeight: 600 } }, '进化账本'),
          button(busy === 'draft' ? '生成中…' : '生成知识库草案', doDraft)),
        summary ? h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 } },
          chip('事件 ' + summary.total), chip('搜索 ' + (summary.by_kind.search || 0)),
          chip('拆解 ' + (summary.by_kind.dissect || 0)), chip('计划 ' + (summary.by_kind.plan || 0)),
          chip('记录 ' + ((summary.by_kind.apply || 0) + (summary.by_kind.rollback || 0) + (summary.by_kind.lesson || 0)))) : null,
        events.map(ev => h('div', { key: ev.id, style: { fontSize: 11, padding: '3px 0', opacity: 0.85 } },
          String(ev.ts || '').slice(0, 19).replace('T', ' ') + ' · ' + ev.kind + ' · ' + ev.subject + ' · ' + (ev.outcome || '')
          + (ev.lesson ? ' · ' + ev.lesson : ''))),
        h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 } },
          h('select', { value: recKind, onChange: e => setRecKind(e.target.value), style: { padding: '4px 6px', borderRadius: 6 } },
            h('option', { value: 'apply' }, 'apply'), h('option', { value: 'rollback' }, 'rollback'), h('option', { value: 'lesson' }, 'lesson')),
          h('select', { value: recOutcome, onChange: e => setRecOutcome(e.target.value), style: { padding: '4px 6px', borderRadius: 6 } },
            h('option', { value: 'success' }, 'success'), h('option', { value: 'failed' }, 'failed'), h('option', { value: 'planned' }, 'planned')),
          h('input', {
            value: recNotes, onChange: e => setRecNotes(e.target.value),
            placeholder: '本次复刻结果 / 失败点 / 经验',
            style: { flex: 1, minWidth: 180, padding: '4px 8px', borderRadius: 6, border: '1px solid rgba(127,127,127,0.4)', background: 'transparent', color: 'inherit' },
          }),
          button(busy === 'record' ? '记录中…' : '记录', doRecord))),
      draft ? h('div', { style: { marginBottom: 10 } },
        h('div', { style: { fontWeight: 600, fontSize: 12, marginBottom: 4 } }, '知识库草案（复制给 WorkBuddy 编译，插件不直接写库）'),
        h('textarea', { value: draft, readOnly: true, rows: 10, style: { width: '100%', fontSize: 11, fontFamily: 'monospace' } })) : null,
      h('div', { style: { fontSize: 11, opacity: 0.6 } },
        '拆解与复刻计划只写隔离数据目录（账本 / 缓存 / staging），不改生产代码；复刻代码仍需过 code-review-sandbox 的 CI + CodeQL。'));
  }

  function Panel() {
    const [tab, setTab] = useState('overview');
    const [snap, setSnap] = useState(null);
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);
    const [partsList, setPartsList] = useState(null);
    const [partsError, setPartsError] = useState('');
    const alive = useRef(true);
    const VIEWS = [
      ['overview', '概览', 'view-overview'],
      ['graph', '关系图', 'view-graph'],
      ['health', '体检', 'view-health'],
      ['devour', '吞噬进化', 'view-devour'],
      ['parts', '零件库', 'view-parts'],
    ];
    const load = (force) => {
      setLoading(true); setError('');
      const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
      const timer = ctrl ? setTimeout(() => ctrl.abort(), 10000) : null;
      return fetch(API + (force ? '?refresh=1' : ''), ctrl ? { signal: ctrl.signal, cache: 'no-store' } : { cache: 'no-store' })
        .then(r => r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status)))
        .then(j => { if (alive.current) setSnap(j); })
        .catch(e => { if (alive.current) setError(String(e?.message || e)); })
        .finally(() => { if (timer) clearTimeout(timer); setLoading(false); });
    };
    const loadParts = () => partsGet('action=list')
      .then(j => { if (alive.current) { setPartsList(j.parts || []); setPartsError(''); } })
      .catch(e => { if (alive.current) setPartsError(String(e?.message || e)); });
    useEffect(() => { alive.current = true; load(false); loadParts(); return () => { alive.current = false; }; }, []);

    const partsById = {};
    (partsList || []).forEach(p => { partsById[p.id] = p; });
    const availableViews = partsList === null
      ? VIEWS.filter(v => v[0] !== 'parts')
      : VIEWS.filter(v => { const p = partsById[v[2]]; return !!(p && p.installed && p.enabled); });
    useEffect(() => {
      if (partsList !== null && availableViews.length && !availableViews.some(v => v[0] === tab)) {
        setTab(availableViews[0][0]);
      }
    }, [partsList]);

    const stats = snap?.stats || {};
    const shownError = [error ? ('快照：' + error) : '', partsError ? ('零件：' + partsError) : ''].filter(Boolean).join('；');
    return h('div', { style: { padding: 16, fontFamily: 'inherit' } },
      h('div', { style: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 } },
        h('div', null,
          h('h2', { style: { margin: 0 } }, '知识库图谱'),
          h('div', { style: { fontSize: 11, opacity: 0.6, marginTop: 3 } },
            partsList ? ('按需加载：' + availableViews.length + ' 个视图已启用 · 共 ' + partsList.length + ' 个零件') : '读取零件状态…')),
        h('button', {
          onClick: () => { load(true); loadParts(); }, disabled: loading,
          style: { padding: '4px 10px', borderRadius: 6, cursor: 'pointer', border: '1px solid currentColor' },
        }, loading ? '扫描中…' : '刷新')),
      h('div', { style: { display: 'flex', gap: 8, marginBottom: 14, flexWrap: 'wrap' } },
        availableViews.map(([id, label]) => h('button', {
          key: id, onClick: () => setTab(id),
          style: { padding: '6px 12px', borderRadius: 16, cursor: 'pointer', border: '1px solid currentColor', background: tab === id ? 'rgba(127,127,127,0.18)' : 'transparent', fontWeight: tab === id ? 600 : 400 },
        }, label))),
      shownError ? h('div', { style: { color: '#e06060', fontSize: 12, marginBottom: 10 } }, shownError) : null,
      !availableViews.length ? h('div', { style: { padding: 16, border: '1px dashed rgba(127,127,127,0.4)', borderRadius: 8, fontSize: 12, opacity: 0.8 } },
        '当前没有已安装并启用的视图零件。请用工具 kb_viz_parts 安装或启用零件。') : null,
      tab === 'overview' && availableViews.some(v => v[0] === 'overview') ? h('div', null,
        h('div', { style: { display: 'flex', gap: 12, flexWrap: 'wrap', fontSize: 12, marginBottom: 14 } },
          ['页面 ' + (stats.pages ?? '-'), '双链 ' + (stats.edges ?? '-'), '红链 ' + (stats.red_links ?? '-'), '索引覆盖 ' + (stats.index_covered ?? '-'), '孤儿 ' + (stats.orphans ?? '-'), '重名 ' + (stats.duplicates ?? '-')]
            .map((t, i) => h('span', { key: i, style: { padding: '4px 8px', border: '1px solid rgba(127,127,127,0.3)', borderRadius: 6 } }, t))),
        h('div', { style: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 18 } },
          h('div', null, h('h3', { style: { fontSize: 13, margin: '0 0 8px' } }, '目录分布'), h(BarRows, { data: stats.folders, color: '#4b8fff' })),
          h('div', null, h('h3', { style: { fontSize: 13, margin: '0 0 8px' } }, '类型分布'), h(BarRows, { data: stats.types, color: '#39b98a' })),
          h('div', null, h('h3', { style: { fontSize: 13, margin: '0 0 8px' } }, '标签 TOP'), h(BarRows, { data: stats.tags, color: '#e0a13a' })))) : null,
      tab === 'graph' && availableViews.some(v => v[0] === 'graph') ? h(GraphView, { snap }) : null,
      tab === 'health' && availableViews.some(v => v[0] === 'health') ? h(HealthView, { snap }) : null,
      tab === 'devour' && availableViews.some(v => v[0] === 'devour') ? h(DevourTab) : null,
      tab === 'parts' && availableViews.some(v => v[0] === 'parts') ? h(PartsTab, { onChanged: () => { loadParts(); } }) : null,
      h('div', { style: { fontSize: 11, opacity: 0.6, marginTop: 12 } }, '只读元数据快照 · 不含笔记正文 · 数据全程本地 · 点击路径在 Obsidian 打开 · 按需加载：仅已安装且启用的视图注册页签'));
  }

  return {
    inject: ['slots'],
    apply(ctx) {
      ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({ name: 'sidebar.panellist', id: PANEL_ID, order: 7, label: () => '知识库图谱' }, Icon));
      ctx.slots.inject('main', () => ctx.slots.register({ name: 'main', key: PANEL_ID }, Panel));
    },
  };
}});
