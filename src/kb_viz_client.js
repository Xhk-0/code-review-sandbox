/* dsh-kb-viz — browser half: read-only knowledge-base visualization with Obsidian links */
window.__ModuleLoader__.load({ id: 'dsh-kb-viz', factory: function (require) {
  const React = require('react');
  const { useState, useEffect, useRef } = React;
  const h = React.createElement;
  const T = {
    accent: 'var(--dsw-alias-brand-primary)',
    green: 'var(--dsw-alias-state-success-primary)',
    amber: 'var(--dsw-alias-state-warn-primary)',
    red: 'var(--dsw-alias-state-error-primary)',
    muted: 'var(--dsw-alias-state-idle-primary)',
    border: 'var(--dsw-alias-border-l1)',
    border2: 'var(--dsw-alias-border-l2)',
    surface: 'var(--dsw-alias-bg-layer-1)',
    surface2: 'var(--dsw-alias-bg-layer-2)',
    base: 'var(--dsw-alias-bg-base)',
  };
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
      style: { color: T.accent, textDecoration: 'none', cursor: 'pointer' },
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
      h('div', { style: { height: 5, background: T.surface2, borderRadius: 3 } },
        h('div', { style: { width: (100 * v / max) + '%', height: '100%', background: color || T.accent, borderRadius: 3 } })))));
  }

  function layoutGraph(nodes, links, width, height) {
    const pos = {};
    const total = nodes.length;
    const golden = Math.PI * (3 - Math.sqrt(5));
    nodes.forEach((node, i) => {
      const radius = Math.sqrt((i + 0.5) / Math.max(1, total)) * Math.min(width, height) * 0.42;
      const angle = i * golden;
      pos[node.path] = {
        x: width / 2 + Math.cos(angle) * radius,
        y: height / 2 + Math.sin(angle) * radius,
        fx: 0, fy: 0,
      };
    });
    const k = Math.sqrt((width * height) / Math.max(1, total)) * 0.55;
    const iterations = 100;
    for (let iter = 0; iter < iterations; iter++) {
      const cool = 1 - iter / iterations;
      for (let i = 0; i < total; i++) {
        const a = pos[nodes[i].path];
        let fx = 0;
        let fy = 0;
        for (let j = 0; j < total; j++) {
          if (i === j) continue;
          const b = pos[nodes[j].path];
          let dx = a.x - b.x;
          let dy = a.y - b.y;
          let dist = Math.sqrt(dx * dx + dy * dy);
          if (dist < 0.01) { dx = (i - j) * 0.01; dy = 0.01; dist = 0.02; }
          const force = (k * k) / dist;
          fx += (dx / dist) * force;
          fy += (dy / dist) * force;
        }
        fx += (width / 2 - a.x) * 0.05;
        fy += (height / 2 - a.y) * 0.05;
        a.fx = fx;
        a.fy = fy;
      }
      links.forEach(link => {
        const a = pos[link.from];
        const b = pos[link.to];
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const dist = Math.sqrt(dx * dx + dy * dy) || 0.01;
        const force = (dist * dist) / k * 0.08;
        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;
        a.fx += fx;
        a.fy += fy;
        b.fx -= fx;
        b.fy -= fy;
      });
      nodes.forEach(node => {
        const p = pos[node.path];
        p.x = Math.max(22, Math.min(width - 22, p.x + (p.fx || 0) * 0.02 * cool));
        p.y = Math.max(22, Math.min(height - 22, p.y + (p.fy || 0) * 0.02 * cool));
        p.fx = 0;
        p.fy = 0;
      });
    }
    return pos;
  }

  function GraphView({ snap }) {
    const root = snap?.root;
    const allNodes = snap?.nodes || [];
    const linkedPaths = {};
    (snap?.edges || []).forEach(e => { linkedPaths[e.from] = true; linkedPaths[e.to] = true; });
    const linkedNodes = allNodes.filter(n => linkedPaths[n.path]);
    const nodes = linkedNodes.slice(0, 60);
    const isolated = allNodes.filter(n => !linkedPaths[n.path]).length;
    const nodeSet = {};
    nodes.forEach(n => { nodeSet[n.path] = true; });
    const edges = (snap?.edges || []).filter(e => nodeSet[e.from] && nodeSet[e.to]);
    const [selected, setSelected] = useState(null);
    const [hovered, setHovered] = useState(null);
    if (!nodes.length) return h('div', { style: { fontSize: 12, opacity: 0.7 } }, allNodes.length ? '当前快照没有可绘制的关系边（' + allNodes.length + ' 个节点未连接）' : '暂无可绘制节点');
    const W = 980, H = 560;
    const pos = layoutGraph(nodes, edges, W, H);
    const degree = {};
    edges.forEach(e => {
      degree[e.from] = (degree[e.from] || 0) + 1;
      degree[e.to] = (degree[e.to] || 0) + 1;
    });
    const topPaths = {};
    nodes.slice().sort((a, b) => (degree[b.path] || 0) - (degree[a.path] || 0)).slice(0, 14).forEach(n => { topPaths[n.path] = true; });
    const focus = selected ? selected.path : hovered;
    const neighbors = selected
      ? edges.filter(e => e.from === selected.path || e.to === selected.path)
        .map(e => nodes.find(n => n.path === (e.from === selected.path ? e.to : e.from)))
        .filter(Boolean)
      : [];
    const colorOf = (type) => type === 'concept' ? T.accent : type === 'source' ? T.green : T.amber;
    const short = (text, max) => { const s = String(text || ''); return s.length > max ? s.slice(0, max) + '…' : s; };
    return h('div', null,
      h('div', { style: { display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', fontSize: 11, opacity: 0.78, marginBottom: 8 } },
        [['概念', T.accent], ['来源', T.green], ['其他', T.amber]].map(([label, color]) => h('span', { key: label, style: { display: 'inline-flex', alignItems: 'center', gap: 5 } },
          h('span', { style: { display: 'inline-block', width: 8, height: 8, borderRadius: 99, background: color } }), label)),
        h('span', { style: { opacity: 0.7 } },
          '节点 ' + nodes.length
          + (isolated ? ' · 孤立节点 ' + isolated + ' 个未绘制' : '')
          + (linkedNodes.length > nodes.length ? ' · 仅显示前 60 个已连接节点' : '')
          + ' · 边 ' + edges.length + ' · 悬停或点击查看名称')),
      h('div', { style: { border: '1px solid ' + T.border, borderRadius: 10, padding: 6, background: T.surface, overflow: 'auto' } },
        h('svg', { viewBox: '0 0 ' + W + ' ' + H, style: { width: '100%', height: 'auto', display: 'block', minWidth: 420, maxHeight: 600 }, role: 'img', 'aria-label': '知识库双链关系图' },
          edges.map((e, i) => {
            const a = pos[e.from], b = pos[e.to];
            const on = focus && (e.from === focus || e.to === focus);
            return h('line', {
              key: 'e-' + i, x1: a.x, y1: a.y, x2: b.x, y2: b.y,
              stroke: on ? T.accent : T.border,
              strokeWidth: on ? 1.8 : 1,
            });
          }),
          nodes.map(n => {
            const p = pos[n.path];
            const r = Math.min(9, 3 + Math.sqrt((degree[n.path] || 0) + 1));
            const focused = focus === n.path;
            return h('circle', {
              key: n.path, cx: p.x, cy: p.y, r: focused ? r + 2 : r, fill: colorOf(n.type),
              stroke: focused ? 'currentColor' : 'transparent', strokeWidth: 1.5,
              style: { cursor: 'pointer' },
              onClick: () => setSelected(n),
              onMouseEnter: () => setHovered(n.path),
              onMouseLeave: () => setHovered(null),
            }, h('title', null, n.title || n.name));
          }),
          nodes.filter(n => topPaths[n.path] || focus === n.path).map(n => {
            const p = pos[n.path];
            return h('text', {
              key: 't-' + n.path, x: p.x + 7, y: p.y + 3, fontSize: 10.5, fill: 'currentColor',
              opacity: focus === n.path ? 1 : 0.82,
              stroke: T.surface, strokeWidth: 3, paintOrder: 'stroke', strokeLinejoin: 'round',
              style: { pointerEvents: 'none', fontWeight: focus === n.path ? 600 : 400 },
            }, short(n.title || n.name, 16));
          })),
      ),
      selected ? h('div', { style: { marginTop: 10, padding: 12, border: '1px solid ' + T.border, borderRadius: 10, fontSize: 12, background: T.surface } },
        h('div', { style: { fontWeight: 600, marginBottom: 4 } }, selected.title || selected.name),
        h('div', { style: { marginBottom: 6, opacity: 0.8 } }, '类型：' + selected.type + ' · 出链 ' + selected.out + ' · 入链 ' + selected.in),
        h('NoteLink', { root, path: selected.path }),
        neighbors.length ? h('div', { style: { marginTop: 8 } },
          h('div', { style: { fontSize: 11, opacity: 0.65, marginBottom: 4 } }, '邻接节点（' + neighbors.length + '）'),
          h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap' } },
            neighbors.slice(0, 12).map(n => h('button', {
              key: n.path, onClick: () => setSelected(n),
              style: { padding: '2px 8px', borderRadius: 10, cursor: 'pointer', background: 'transparent', color: 'inherit', border: '1px solid ' + T.border, fontSize: 11 },
            }, short(n.title || n.name, 18))))) : null) : null,
      h('div', { style: { fontSize: 11, opacity: 0.6, marginTop: 8 } }, '力导向布局 · 仅高连接节点默认显示标签 · 点击节点查看邻接并打开原笔记'));
  }

  function HealthView({ snap }) {
    const root = snap?.root;
    const health = snap?.health || {};
    const statOf = (key, rows) => (snap?.stats && typeof snap.stats[key] === 'number') ? snap.stats[key] : rows.length;
    const sections = [
      { key: 'red_links', label: '红链', cap: 100, rows: health.red_links || [], color: T.red, render: (r) => h('span', null, h('NoteLink', { root, path: r.from }), ' → [[' + r.target + ']]') },
      { key: 'duplicates', label: '重名页', cap: 50, rows: health.duplicates || [], color: T.amber, render: (r) => h('span', null, r.name + ' × ' + r.paths.length + '：', r.paths.map((p, i) => h('span', { key: i }, i ? '、' : '', h(NoteLink, { root, path: p, label: p })))) },
      { key: 'index_missing', label: '未进 index.md', cap: 50, rows: health.index_missing || [], color: T.accent, render: (r) => h(NoteLink, { root, path: r }) },
      { key: 'orphans', label: '孤儿页', cap: 50, rows: health.orphans || [], color: T.green, render: (r) => h(NoteLink, { root, path: r }) },
    ];
    const [section, setSection] = useState('red_links');
    const active = sections.find(s => s.key === section) || sections[0];
    const total = sections.reduce((sum, s) => sum + statOf(s.key, s.rows), 0);
    return h('div', null,
      h('div', { style: { display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center', marginBottom: 10, fontSize: 12, opacity: 0.78 } },
        h('span', null, '体检共发现问题 ' + total + ' 项'),
        h('span', { style: { opacity: 0.7 } }, '按类别查看，列表可滚动')),
      h('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 } },
        sections.map(sec => h('button', {
          key: sec.key, onClick: () => setSection(sec.key),
          style: {
            padding: '6px 12px', borderRadius: 16, cursor: 'pointer',
            border: '1px solid ' + (section === sec.key ? sec.color : T.border),
            background: section === sec.key ? T.surface2 : 'transparent',
            color: 'inherit', fontWeight: section === sec.key ? 600 : 400,
          },
        }, sec.label + ' ' + statOf(sec.key, sec.rows)))),
      h('div', { style: { border: '1px solid ' + T.border, borderRadius: 10, padding: 12, background: T.surface } },
        h('div', { style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 8 } },
          h('div', { style: { fontWeight: 600 } }, active.label + '（' + statOf(active.key, active.rows) + '）'),
          h('div', { style: { fontSize: 11, opacity: 0.6 } }, '快照最多保留 ' + active.cap + ' 条')),
        active.rows.length
          ? h('div', { style: { maxHeight: 520, overflow: 'auto', fontSize: 12, lineHeight: 1.9, paddingRight: 4 } },
            active.rows.map((r, i) => h('div', { key: i, style: { display: 'flex', gap: 8, padding: '3px 0', borderBottom: '1px solid ' + T.border } },
              h('span', { style: { opacity: 0.4, minWidth: 26, fontSize: 11 } }, String(i + 1).padStart(2, '0')),
              h('span', null, active.render(r)))))
          : h('div', { style: { fontSize: 12, opacity: 0.65, padding: '8px 0' } }, '✓ 本类暂无问题'),
        statOf(active.key, active.rows) > active.rows.length
          ? h('div', { style: { fontSize: 11, opacity: 0.6, marginTop: 8 } }, '快照仅保留前 ' + active.rows.length + ' 条；完整总数 ' + statOf(active.key, active.rows) + ' 条，完整数据以 Lint 为准。')
          : null));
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
    const [statusFilter, setStatusFilter] = useState('all');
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

    const allParts = (data && data.parts) || [];
    const parts = allParts.filter(part => statusFilter === 'all' || (statusFilter === 'installed' ? part.installed : !part.installed));
    const categories = (data && data.categories) || [];
    const chip = (text, key, color) => h('span', {
      key,
      style: { padding: '2px 7px', borderRadius: 10, fontSize: 11, border: '1px solid ' + (color || T.border), color: color || 'inherit' },
    }, text);
    const btn = (label, onClick, disabled, danger) => h('button', {
      onClick, disabled: !!disabled || !!busy,
      style: { padding: '4px 10px', borderRadius: 6, cursor: 'pointer', border: '1px solid ' + (danger ? T.red : 'currentColor'), color: danger ? T.red : 'inherit', background: 'transparent' },
    }, label);
    const statusChip = (part) => part.locked
      ? chip('核心 · 锁定', null, T.amber)
      : part.installed
        ? (part.enabled ? chip('已启用', null, T.green) : chip('已停用', null, T.muted))
        : chip('未安装', null, T.muted);
    const dependencyText = (dep) => dep.name + ' (' + dep.id + ') ' + (dep.constraint || '*') + ' · '
      + (dep.satisfied && dep.installed && dep.enabled ? '已满足' : dep.installed ? (dep.enabled ? '版本不满足' : '已停用') : '未安装');

    return h('div', null,
      h('div', { style: { fontSize: 12, opacity: 0.75, marginBottom: 10 } },
        '零件库：仅安装并启用的视图才注册页签；后端动作按零件启停按需加载。'
        + (data ? (' 已安装 ' + data.installed_count + ' 个 / 已启用 ' + data.enabled_count + ' 个 / 共 ' + data.catalog_count + ' 个零件') : ' 加载中…')),
      data ? h('div', { style: { height: 5, borderRadius: 3, background: T.surface2, overflow: 'hidden', marginBottom: 12 } },
        h('div', { style: { width: (100 * data.enabled_count / Math.max(1, data.catalog_count)) + '%', height: '100%', background: T.green, borderRadius: 3 } })) : null,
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
          style: { flex: 1, minWidth: 200, padding: '5px 8px', borderRadius: 6, border: '1px solid ' + T.border, background: 'transparent', color: 'inherit' },
        }),
        btn('检索', () => applyFilter(category, query), false)),
      h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 12, alignItems: 'center', fontSize: 11 } },
        h('span', { style: { opacity: 0.6 } }, '状态筛选'),
        [['all', '全部'], ['installed', '已安装'], ['missing', '未安装']].map(([id, label]) => h('button', {
          key: id, onClick: () => setStatusFilter(id),
          style: { padding: '3px 10px', borderRadius: 12, cursor: 'pointer', border: '1px solid ' + (statusFilter === id ? 'currentColor' : T.border), background: statusFilter === id ? T.surface2 : 'transparent', color: 'inherit', fontSize: 11, fontWeight: statusFilter === id ? 600 : 400 },
        }, label))),
      error ? h('div', { style: { color: T.amber, fontSize: 12, marginBottom: 8 } }, '提示：' + error) : null,
      notice ? h('div', { style: { color: T.green, fontSize: 12, marginBottom: 8 } }, notice) : null,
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
        style: { border: '1px solid ' + T.border, borderRadius: 8, padding: 12, marginBottom: 10, opacity: part.installed ? 1 : 0.87 },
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
      style: { padding: '3px 8px', border: '1px solid ' + T.border, borderRadius: 6, fontSize: 11 },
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
          style: { flex: 1, minWidth: 200, padding: '5px 8px', borderRadius: 6, border: '1px solid ' + T.border, background: 'transparent', color: 'inherit' },
        }),
        button(busy === 'search' ? '搜索中…' : '搜索', doSearch)),
      error ? h('div', { style: { color: T.red, fontSize: 12, marginBottom: 10 } }, '出错：' + error) : null,
      results.length ? h('div', { style: { marginBottom: 14, border: '1px solid ' + T.border, borderRadius: 8, padding: 10 } },
        h('div', { style: { fontWeight: 600, marginBottom: 6 } }, '候选插件 (' + results.length + ')'),
        results.map((item, i) => h('div', {
          key: (item.full_name || 'item') + i,
          style: { padding: '6px 0', borderTop: i ? '1px solid ' + T.border : 'none', fontSize: 12 },
        },
          h('div', { style: { display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center' } },
            h('div', null,
              h('div', { style: { fontWeight: 600 } }, item.full_name),
              h('div', { style: { opacity: 0.8 } }, (item.description || '(无描述)').slice(0, 140)),
              h('div', { style: { opacity: 0.65, marginTop: 2 } },
                '★ ' + (item.stars || 0) + ' · 许可证 ' + (item.license || '未知')
                + (item.risks && item.risks.length ? ' · 风险 ' + item.risks.join(',') : ''))),
            button('拆解', () => doDissect(item), busy === 'dissect'))))) : null,
      dissection ? h('div', { style: { marginBottom: 14, border: '1px solid ' + T.border, borderRadius: 8, padding: 10 } },
        h('div', { style: { fontWeight: 600, marginBottom: 4 } },
          '拆解：' + dissection.name + (dissection.version ? '@' + dissection.version : '')),
        h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 } },
          chip('零件 ' + dissection.stats.parts), chip('工具 ' + dissection.stats.tools),
          chip('槽位 ' + dissection.stats.slots), chip('路由 ' + dissection.stats.routes),
          chip('配置 ' + dissection.stats.config), chip('许可证 ' + (dissection.license || '未知'))),
        dissection.risks && dissection.risks.length
          ? h('div', { style: { color: T.amber, fontSize: 11, marginBottom: 6 } }, '风险：' + dissection.risks.join(', ')) : null,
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
      plan ? h('div', { style: { marginBottom: 14, border: '1px solid ' + T.border, borderRadius: 8, padding: 10 } },
        h('div', { style: { fontWeight: 600, marginBottom: 4 } }, '复刻计划（未改动生产代码）'),
        (plan.plan.warnings || []).map((warning, i) => h('div', { key: i, style: { color: T.amber, fontSize: 11 } }, '⚠ ' + warning)),
        h('ol', { style: { fontSize: 12, margin: '6px 0 8px', paddingLeft: 20 } },
          (plan.plan.steps || []).map(step => h('li', { key: step.id, style: { marginBottom: 3 } },
            h('b', null, step.title), '：' + step.detail))),
        h('div', { style: { fontSize: 11, opacity: 0.7 } }, 'staging：' + ((plan.staging && plan.staging.staging_dir) || '')),
        h('div', { style: { fontSize: 11, opacity: 0.7, marginTop: 6 } }, '检查项：' + (plan.plan.checks || []).join('；'))) : null,
      h('div', { style: { marginBottom: 14, border: '1px solid ' + T.border, borderRadius: 8, padding: 10 } },
        h('div', { style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 } },
          h('div', { style: { fontWeight: 600 } }, '进化账本'),
          button(busy === 'draft' ? '生成中…' : '生成知识库草案', doDraft)),
        summary ? h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 } },
          chip('事件 ' + summary.total), chip('搜索 ' + (summary.by_kind.search || 0)),
          chip('拆解 ' + (summary.by_kind.dissect || 0)), chip('计划 ' + (summary.by_kind.plan || 0)),
          chip('记录 ' + ((summary.by_kind.apply || 0) + (summary.by_kind.rollback || 0) + (summary.by_kind.lesson || 0)))) : null,
        h('div', { style: { fontSize: 11, opacity: 0.65, marginBottom: 4 } }, '最近事件'),
        h('div', { style: { maxHeight: 250, overflow: 'auto', border: '1px solid ' + T.border, borderRadius: 8, marginBottom: 4 } },
          events.length ? events.map(ev => {
            const kindColor = { search: T.accent, fetch: T.accent, dissect: T.green, plan: T.amber, lesson: T.amber, record: T.green }[ev.kind] || T.muted;
            const outcomeColor = ev.outcome === 'success' ? T.green : ev.outcome === 'failed' ? T.red : T.muted;
            const when = ev.ts ? new Date(ev.ts).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }) : '';
            return h('div', { key: ev.id, style: { padding: '7px 10px', borderBottom: '1px solid ' + T.border, fontSize: 11 } },
              h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginBottom: 2 } },
                h('span', { style: { display: 'inline-block', width: 6, height: 6, borderRadius: 99, background: kindColor } }),
                h('span', { style: { fontWeight: 600 } }, ev.kind || ''),
                h('span', { style: { opacity: 0.6 } }, when),
                h('span', { style: { color: outcomeColor, border: '1px solid currentColor', borderRadius: 8, padding: '0 5px', fontSize: 10 } }, ev.outcome || 'info')),
              h('div', { style: { opacity: 0.85 } }, ev.subject || ''),
              ev.lesson
                ? h('div', { style: { opacity: 0.72, marginTop: 2, lineHeight: 1.5 } }, ev.lesson)
                : (ev.summary ? h('div', { style: { opacity: 0.62, marginTop: 2 } }, ev.summary) : null));
          }) : h('div', { style: { padding: 10, fontSize: 11, opacity: 0.6 } }, '尚无进化事件')),
        h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 } },
          h('select', { value: recKind, onChange: e => setRecKind(e.target.value), style: { padding: '4px 6px', borderRadius: 6 } },
            h('option', { value: 'apply' }, 'apply'), h('option', { value: 'rollback' }, 'rollback'), h('option', { value: 'lesson' }, 'lesson')),
          h('select', { value: recOutcome, onChange: e => setRecOutcome(e.target.value), style: { padding: '4px 6px', borderRadius: 6 } },
            h('option', { value: 'success' }, 'success'), h('option', { value: 'failed' }, 'failed'), h('option', { value: 'planned' }, 'planned')),
          h('input', {
            value: recNotes, onChange: e => setRecNotes(e.target.value),
            placeholder: '本次复刻结果 / 失败点 / 经验',
            style: { flex: 1, minWidth: 180, padding: '4px 8px', borderRadius: 6, border: '1px solid ' + T.border, background: 'transparent', color: 'inherit' },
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
          style: { padding: '6px 12px', borderRadius: 16, cursor: 'pointer', border: '1px solid currentColor', background: tab === id ? T.surface2 : 'transparent', fontWeight: tab === id ? 600 : 400 },
        }, label))),
      shownError ? h('div', { style: { color: T.red, fontSize: 12, marginBottom: 10 } }, shownError) : null,
      !availableViews.length ? h('div', { style: { padding: 16, border: '1px dashed ' + T.border, borderRadius: 8, fontSize: 12, opacity: 0.8 } },
        '当前没有已安装并启用的视图零件。请用工具 kb_viz_parts 安装或启用零件。') : null,
      tab === 'overview' && availableViews.some(v => v[0] === 'overview') ? h('div', null,
        h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 10, marginBottom: 16 } },
          [
            ['页面总数', stats.pages, T.accent],
            ['双向链接', stats.edges, T.accent],
            ['红链', stats.red_links, T.red],
            ['索引覆盖', stats.index_covered, T.green],
            ['孤儿页', stats.orphans, T.amber],
            ['重名组', stats.duplicates, T.amber],
          ].map(([label, value, color]) => h('div', {
            key: label,
            style: { border: '1px solid ' + T.border, borderRadius: 10, padding: '10px 12px', background: T.surface },
          },
            h('div', { style: { fontSize: 11, opacity: 0.65, marginBottom: 4 } }, label),
            h('div', { style: { fontSize: 22, fontWeight: 650, lineHeight: 1.1, color } }, value ?? '—')))),
        h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 14 } },
          [
            ['目录分布', stats.folders, T.accent],
            ['类型分布', stats.types, T.green],
            ['标签 TOP', stats.tags, T.amber],
          ].map(([title, data, color]) => h('div', {
            key: title,
            style: { border: '1px solid ' + T.border, borderRadius: 10, padding: 12, background: T.surface },
          },
            h('h3', { style: { fontSize: 13, margin: '0 0 10px' } }, title),
            h(BarRows, { data, color }))))) : null,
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
