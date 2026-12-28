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

  function Panel() {
    const [tab, setTab] = useState('overview');
    const [snap, setSnap] = useState(null);
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);
    const alive = useRef(true);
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
    useEffect(() => { alive.current = true; load(false); return () => { alive.current = false; }; }, []);

    const stats = snap?.stats || {};
    return h('div', { style: { padding: 16, fontFamily: 'inherit' } },
      h('div', { style: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 } },
        h('h2', { style: { margin: 0 } }, '知识库图谱'),
        h('button', { onClick: () => load(true), disabled: loading, style: { padding: '4px 10px', borderRadius: 6, cursor: 'pointer', border: '1px solid currentColor' } }, loading ? '扫描中…' : '刷新')),
      h('div', { style: { display: 'flex', gap: 8, marginBottom: 14 } },
        [['overview', '概览'], ['graph', '关系图'], ['health', '体检']].map(([id, label]) => h('button', {
          key: id, onClick: () => setTab(id),
          style: { padding: '6px 12px', borderRadius: 6, cursor: 'pointer', border: '1px solid currentColor', background: tab === id ? 'rgba(127,127,127,0.18)' : 'transparent', fontWeight: tab === id ? 600 : 400 },
        }, label))),
      error ? h('div', { style: { color: '#e06060', fontSize: 12, marginBottom: 10 } }, '读取失败：' + error) : null,
      tab === 'overview' ? h('div', null,
        h('div', { style: { display: 'flex', gap: 12, flexWrap: 'wrap', fontSize: 12, marginBottom: 14 } },
          ['页面 ' + (stats.pages ?? '-'), '双链 ' + (stats.edges ?? '-'), '红链 ' + (stats.red_links ?? '-'), '索引覆盖 ' + (stats.index_covered ?? '-'), '孤儿 ' + (stats.orphans ?? '-'), '重名 ' + (stats.duplicates ?? '-')]
            .map((t, i) => h('span', { key: i, style: { padding: '4px 8px', border: '1px solid rgba(127,127,127,0.3)', borderRadius: 6 } }, t))),
        h('div', { style: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 18 } },
          h('div', null, h('h3', { style: { fontSize: 13, margin: '0 0 8px' } }, '目录分布'), h(BarRows, { data: stats.folders, color: '#4b8fff' })),
          h('div', null, h('h3', { style: { fontSize: 13, margin: '0 0 8px' } }, '类型分布'), h(BarRows, { data: stats.types, color: '#39b98a' })),
          h('div', null, h('h3', { style: { fontSize: 13, margin: '0 0 8px' } }, '标签 TOP'), h(BarRows, { data: stats.tags, color: '#e0a13a' })))) : null,
      tab === 'graph' ? h(GraphView, { snap }) : null,
      tab === 'health' ? h(HealthView, { snap }) : null,
      h('div', { style: { fontSize: 11, opacity: 0.6, marginTop: 12 } }, '只读元数据快照 · 不含笔记正文 · 数据全程本地 · 点击路径在 Obsidian 打开'));
  }

  return {
    inject: ['slots'],
    apply(ctx) {
      ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({ name: 'sidebar.panellist', id: PANEL_ID, order: 7, label: () => '知识库图谱' }, Icon));
      ctx.slots.inject('main', () => ctx.slots.register({ name: 'main', key: PANEL_ID }, Panel));
    },
  };
}});
