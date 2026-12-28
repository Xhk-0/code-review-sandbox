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
  const PALETTE_VARS = {
    accent: '--dsw-alias-brand-primary',
    green: '--dsw-alias-state-success-primary',
    amber: '--dsw-alias-state-warn-primary',
    red: '--dsw-alias-state-error-primary',
    muted: '--dsw-alias-state-idle-primary',
    border: '--dsw-alias-border-l1',
    border2: '--dsw-alias-border-l2',
    surface: '--dsw-alias-bg-layer-1',
    surface2: '--dsw-alias-bg-layer-2',
    base: '--dsw-alias-bg-base',
  };

  function readPalette(element) {
    const target = element || (typeof document !== 'undefined' ? document.body : null);
    const cs = typeof getComputedStyle === 'function' && target ? getComputedStyle(target) : null;
    const out = {};
    Object.keys(PALETTE_VARS).forEach(key => {
      out[key] = cs ? cs.getPropertyValue(PALETTE_VARS[key]).trim() : '';
    });
    out.text = cs ? cs.color : '';
    out.font = cs ? cs.fontFamily : '';
    return out;
  }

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

  function BarRows({ data, color, limit = 10 }) {
    const all = Object.entries(data || {});
    const entries = limit > 0 ? all.slice(0, limit) : all;
    const max = Math.max(1, ...entries.map(([, v]) => v));
    return h('div', null, entries.map(([k, v]) => h('div', { key: k, style: { marginBottom: 6, fontSize: 12 } },
      h('div', { style: { display: 'flex', justifyContent: 'space-between', marginBottom: 2 } }, h('span', null, k), h('span', { style: { opacity: 0.7 } }, v)),
      h('div', { style: { height: 5, background: T.surface2, borderRadius: 3 } },
        h('div', { style: { width: (100 * v / max) + '%', height: '100%', background: color || T.accent, borderRadius: 3 } })))));
  }

  function Card(props) {
    const { children, style, onClick } = props || {};
    const rest = {};
    Object.keys(props || {}).forEach(key => { if (key !== 'children' && key !== 'style' && key !== 'onClick') rest[key] = props[key]; });
    const clickable = typeof onClick === 'function';
    const click = clickable ? (event) => {
      const target = event && event.target;
      if (target && target.closest && target.closest('button, input, select, textarea, a, label')) return;
      onClick(event);
    } : undefined;
    const base = {
      background: T.surface, border: '1px solid ' + T.border, borderRadius: 12, padding: 14,
      display: 'flex', flexDirection: 'column', gap: 10, minWidth: 0, boxSizing: 'border-box',
    };
    if (clickable) base.cursor = 'pointer';
    return h('section', Object.assign({}, rest, {
      style: Object.assign(base, style || {}),
      onClick: click,
      role: rest.role || (clickable ? 'button' : undefined),
      tabIndex: rest.tabIndex !== undefined ? rest.tabIndex : (clickable ? 0 : undefined),
      onKeyDown: rest.onKeyDown || (clickable ? (event) => {
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onClick(event); }
      } : undefined),
    }), children);
  }

  function CardHeader({ eyebrow, title, subtitle, badge, actions }) {
    return h('div', { style: { display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'flex-start' } },
      h('div', { style: { minWidth: 0, flex: '1 1 200px' } },
        eyebrow ? h('div', { style: { fontSize: 10.5, letterSpacing: 0.8, opacity: 0.55, marginBottom: 3 } }, eyebrow) : null,
        h('div', { style: { fontWeight: 650, fontSize: 14, lineHeight: 1.35, overflowWrap: 'anywhere' } }, title),
        subtitle ? h('div', { style: { fontSize: 11, opacity: 0.65, marginTop: 3, lineHeight: 1.55, overflowWrap: 'anywhere' } }, subtitle) : null),
      (badge || actions) ? h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', flexShrink: 0 } }, badge, actions) : null);
  }

  function Chip({ children, color, title }) {
    return h('span', {
      title,
      style: {
        display: 'inline-flex', alignItems: 'center', gap: 4, padding: '2px 8px', borderRadius: 999,
        border: '1px solid ' + (color || T.border), color: color || 'inherit', fontSize: 11,
        lineHeight: 1.55, whiteSpace: 'nowrap', maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis',
      },
    }, children);
  }

  function ActionButton({ label, onClick, disabled, tone, small, title }) {
    const color = tone === 'danger' ? T.red : tone === 'accent' ? T.accent : 'inherit';
    const border = tone === 'danger' ? T.red : tone === 'accent' ? T.accent : T.border2;
    return h('button', {
      type: 'button', title, onClick, disabled: !!disabled,
      style: {
        padding: small ? '3px 9px' : '5px 11px', borderRadius: 8, font: 'inherit', fontSize: small ? 11 : 12,
        cursor: disabled ? 'not-allowed' : 'pointer', border: '1px solid ' + border, color,
        background: tone === 'accent' ? T.surface2 : 'transparent', opacity: disabled ? 0.5 : 1,
        whiteSpace: 'nowrap',
      },
    }, label);
  }

  function ActionRow({ children, style }) {
    return h('div', { style: Object.assign({ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }, style || {}) }, children);
  }

  function MiniStat({ label, value, color, hint }) {
    return h('div', { style: { border: '1px solid ' + T.border, borderRadius: 10, padding: '8px 10px', background: T.surface2, minWidth: 0 } },
      h('div', { style: { fontSize: 10.5, opacity: 0.6, marginBottom: 2 } }, label),
      h('div', { style: { fontSize: 18, fontWeight: 650, lineHeight: 1.2, color: color || 'inherit', overflowWrap: 'anywhere' } }, value === undefined || value === null ? '—' : value),
      hint ? h('div', { style: { fontSize: 10.5, opacity: 0.55, marginTop: 2, overflowWrap: 'anywhere' } }, hint) : null);
  }

  function KpiCard({ label, value, hint, color, actionLabel, onClick }) {
    return h(Card, { onClick, style: { padding: 12, gap: 5 } },
      h('div', { style: { display: 'flex', justifyContent: 'space-between', gap: 6, alignItems: 'center' } },
        h('div', { style: { fontSize: 11, opacity: 0.65 } }, label),
        actionLabel ? h('span', { style: { fontSize: 11, color: T.accent } }, actionLabel + ' →') : null),
      h('div', { style: { fontSize: 24, fontWeight: 650, lineHeight: 1.1, color: color || 'inherit' } }, value === undefined || value === null ? '—' : value),
      hint ? h('div', { style: { fontSize: 11, opacity: 0.6, lineHeight: 1.45 } }, hint) : null);
  }

  function AlertCard({ tone, title, children }) {
    const color = tone === 'danger' ? T.red : tone === 'ok' ? T.green : T.amber;
    return h('div', { style: { border: '1px solid ' + color, borderRadius: 10, padding: '9px 11px', fontSize: 12, background: T.surface2, lineHeight: 1.6 } },
      title ? h('div', { style: { fontWeight: 600, color, marginBottom: 2 } }, title) : null,
      children || null);
  }

  function EmptyCard({ title, hint, action }) {
    return h(Card, { style: { borderStyle: 'dashed', alignItems: 'flex-start' } },
      h('div', { style: { fontWeight: 600, fontSize: 13 } }, title),
      hint ? h('div', { style: { fontSize: 12, opacity: 0.65, lineHeight: 1.6 } }, hint) : null,
      action || null);
  }

  function DistributionCard({ title, data, color }) {
    const [expanded, setExpanded] = useState(false);
    const count = Object.keys(data || {}).length;
    return h(Card, null,
      h(CardHeader, { title, subtitle: '共 ' + count + ' 项', badge: h(Chip, { color }, 'TOP ' + Math.min(8, count)) }),
      h(BarRows, { data, color, limit: expanded ? 0 : 8 }),
      count > 8 ? h(ActionRow, null, h(ActionButton, { label: expanded ? '收起' : '展开全部 ' + count + ' 项', onClick: () => setExpanded(v => !v), small: true })) : null);
  }

  const FORCE = {
    REPULSION: 650, SPRING: 0.28, CENTER: 0.0011, COLLISION_GAP: 6,
    FRICTION: 0.85, ALPHA_DECAY: 0.985, ALPHA_MIN: 0.01, RADIUS_MIN: 4.8, RADIUS_MAX: 20.8,
  };

  function shortText(text, max) {
    const s = String(text || '');
    return s.length > max ? s.slice(0, max - 1) + '…' : s;
  }

  function adjacencyOf(edges) {
    const map = new Map();
    edges.forEach(edge => {
      if (!map.has(edge.from)) map.set(edge.from, new Set());
      if (!map.has(edge.to)) map.set(edge.to, new Set());
      map.get(edge.from).add(edge.to);
      map.get(edge.to).add(edge.from);
    });
    return map;
  }

  function levelsFrom(adjacency, roots, maxDepth) {
    const levels = new Map();
    const queue = [];
    roots.forEach(id => { if (!levels.has(id)) { levels.set(id, 0); queue.push(id); } });
    while (queue.length) {
      const current = queue.shift();
      const depth = levels.get(current);
      if (depth >= maxDepth) continue;
      (adjacency.get(current) || []).forEach(next => {
        if (!levels.has(next)) { levels.set(next, depth + 1); queue.push(next); }
      });
    }
    return levels;
  }

  function StarGraph({ snap }) {
    const root = snap && snap.root;
    const data = React.useMemo(() => {
      const allNodes = (snap && snap.nodes) || [];
      const linked = new Set();
      ((snap && snap.edges) || []).forEach(edge => { linked.add(edge.from); linked.add(edge.to); });
      const connected = allNodes.filter(node => linked.has(node.path));
      const nodes = connected.slice(0, 60);
      const nodeSet = new Set(nodes.map(node => node.path));
      const edges = ((snap && snap.edges) || []).filter(edge => nodeSet.has(edge.from) && nodeSet.has(edge.to));
      const isolated = allNodes.filter(node => !linked.has(node.path)).length;
      return { nodes, edges, isolated, connectedCount: connected.length };
    }, [snap]);
    const [selected, setSelected] = useState(null);
    const [query, setQuery] = useState('');
    const [localDepth, setLocalDepth] = useState(0);
    const canvasRef = useRef(null);
    const wrapRef = useRef(null);
    const apiRef = useRef(null);
    const metaRef = useRef({ selected: null, hover: null, query: '', localDepth: 0, nodes: [], edges: [], adjacency: new Map() });
    const posRef = useRef(new Map());
    const transformRef = useRef(null);

    useEffect(() => {
      metaRef.current.query = query;
      metaRef.current.localDepth = Number(localDepth) || 0;
      if (apiRef.current) apiRef.current.redraw();
    }, [query, localDepth]);

    useEffect(() => {
      metaRef.current.selected = selected;
      if (apiRef.current) apiRef.current.redraw();
    }, [selected]);

    useEffect(() => {
      const canvas = canvasRef.current;
      if (!canvas) return undefined;
      const meta = metaRef.current;
      const oldPositions = posRef.current;
      const degrees = {};
      data.edges.forEach(edge => {
        degrees[edge.from] = (degrees[edge.from] || 0) + 1;
        degrees[edge.to] = (degrees[edge.to] || 0) + 1;
      });
      const maxDegree = Math.max(1, ...data.nodes.map(node => degrees[node.path] || 0));
      const golden = Math.PI * (3 - Math.sqrt(5));
      const nodes = data.nodes.map((node, index) => {
        const degree = degrees[node.path] || 0;
        const previous = oldPositions.get(node.path);
        const angle = index * golden;
        const radius = 40 * Math.sqrt(index + 1);
        const r = FORCE.RADIUS_MIN + Math.sqrt(degree / maxDegree) * (FORCE.RADIUS_MAX - FORCE.RADIUS_MIN);
        return {
          path: node.path, title: node.title || node.name || node.path, name: node.name || node.title || node.path,
          type: node.type || 'other', out: node.out, in: node.in, degree,
          r, x: previous ? previous.x : Math.cos(angle) * radius, y: previous ? previous.y : Math.sin(angle) * radius,
          vx: 0, vy: 0,
        };
      });
      const byPath = new Map(nodes.map(node => [node.path, node]));
      const edges = data.edges.filter(edge => byPath.has(edge.from) && byPath.has(edge.to));
      const adjacency = adjacencyOf(edges);
      const hub = nodes.slice().sort((a, b) => b.degree - a.degree)[0] || null;
      meta.nodes = nodes;
      meta.edges = edges;
      meta.adjacency = adjacency;
      if (meta.selected && !byPath.has(meta.selected)) {
        meta.selected = null;
        setSelected(null);
      }
      nodes.forEach(node => oldPositions.set(node.path, { x: node.x, y: node.y }));
      posRef.current = oldPositions;

      if (!nodes.length) return undefined;

      let ctx = null;
      let cssW = 960;
      let cssH = 500;
      let dpr = 1;
      let palette = readPalette(canvas);
      let alpha = 0.9;
      let transform = transformRef.current || { k: 1, x: 0, y: 0 };
      let fitted = !!transformRef.current;
      let drag = null;
      let pan = null;
      let raf = 0;
      let disposed = false;
      let autoFit = true;

      function visible() {
        const depth = Number(meta.localDepth) || 0;
        if (depth > 0) {
          const rootId = meta.selected && byPath.has(meta.selected) ? meta.selected : (hub && hub.path);
          if (rootId) {
            const levels = levelsFrom(adjacency, [rootId], depth);
            return nodes.filter(node => levels.has(node.path));
          }
        }
        return nodes;
      }

      function toScreen(node) {
        return { x: node.x * transform.k + transform.x, y: node.y * transform.k + transform.y, r: node.r * transform.k };
      }

      function fitView() {
        if (!nodes.length) return;
        let minX = Infinity;
        let minY = Infinity;
        let maxX = -Infinity;
        let maxY = -Infinity;
        nodes.forEach(node => {
          minX = Math.min(minX, node.x - node.r);
          minY = Math.min(minY, node.y - node.r);
          maxX = Math.max(maxX, node.x + node.r);
          maxY = Math.max(maxY, node.y + node.r);
        });
        const bw = Math.max(1, maxX - minX);
        const bh = Math.max(1, maxY - minY);
        const k = Math.max(0.12, Math.min(2.5, Math.min((cssW - 80) / bw, (cssH - 80) / bh)));
        transform = { k, x: cssW / 2 - ((minX + maxX) / 2) * k, y: cssH / 2 - ((minY + maxY) / 2) * k };
        transformRef.current = transform;
      }

      function nodeColor(type) {
        return type === 'concept' ? palette.accent : type === 'source' ? palette.green : palette.amber;
      }

      function draw() {
        if (!ctx || disposed) return;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, cssW, cssH);
        ctx.globalAlpha = 1;
        ctx.lineJoin = 'round';
        const visibleNodes = visible();
        const visibleSet = new Set(visibleNodes.map(node => node.path));
        const needle = String(meta.query || '').trim().toLowerCase();
        const hits = new Set();
        if (needle) {
          nodes.forEach(node => {
            const haystack = (String(node.title || '') + ' ' + String(node.name || '') + ' ' + String(node.path || '')).toLowerCase();
            if (haystack.indexOf(needle) >= 0) hits.add(node.path);
          });
        }
        const levels = new Map();
        const merge = source => {
          source.forEach((level, id) => {
            if (!levels.has(id) || level < levels.get(id)) levels.set(id, level);
          });
        };
        if (meta.selected && byPath.has(meta.selected)) merge(levelsFrom(adjacency, [meta.selected], 2));
        if (meta.hover && byPath.has(meta.hover)) merge(levelsFrom(adjacency, [meta.hover], 1));
        if (hits.size) merge(levelsFrom(adjacency, Array.from(hits), 1));
        const hasLevels = levels.size > 0;
        const brightness = id => {
          if (!hasLevels) return 1;
          if (!levels.has(id)) return 0.12;
          const level = levels.get(id);
          return level === 0 ? 1 : level === 1 ? 0.8 : level === 2 ? 0.35 : 0.12;
        };
        const edgeAlpha = edge => {
          if (!hasLevels) return 0.3;
          const a = levels.get(edge.from);
          const b = levels.get(edge.to);
          if (a === 0 || b === 0) return 0.8;
          if ((a !== undefined && a <= 2) || (b !== undefined && b <= 2)) return 0.35;
          return 0.06;
        };
        edges.forEach(edge => {
          if (!visibleSet.has(edge.from) || !visibleSet.has(edge.to)) return;
          const a = byPath.get(edge.from);
          const b = byPath.get(edge.to);
          if (!a || !b) return;
          const sa = toScreen(a);
          const sb = toScreen(b);
          const ea = edgeAlpha(edge);
          ctx.globalAlpha = ea;
          ctx.strokeStyle = ea >= 0.8 ? palette.accent : palette.border;
          ctx.lineWidth = ea >= 0.8 ? 2 : 1.3;
          ctx.beginPath();
          ctx.moveTo(sa.x, sa.y);
          ctx.lineTo(sb.x, sb.y);
          ctx.stroke();
        });
        const topPaths = new Set(visibleNodes.slice().sort((a, b) => b.degree - a.degree).slice(0, 14).map(node => node.path));
        const labels = [];
        ctx.globalAlpha = 1;
        ctx.font = '12px ' + (palette.font || 'sans-serif');
        visibleNodes.forEach(node => {
          const b = brightness(node.path);
          const s = toScreen(node);
          ctx.globalAlpha = b;
          ctx.beginPath();
          ctx.arc(s.x, s.y, Math.max(2, s.r), 0, Math.PI * 2);
          ctx.fillStyle = nodeColor(node.type);
          ctx.fill();
          if (node.path === meta.selected || node.path === meta.hover) {
            ctx.globalAlpha = 1;
            ctx.lineWidth = 2;
            ctx.strokeStyle = node.path === meta.selected ? palette.accent : palette.text;
            ctx.beginPath();
            ctx.arc(s.x, s.y, Math.max(4, s.r + 2), 0, Math.PI * 2);
            ctx.stroke();
          }
          const wanted = node.path === meta.selected || hits.has(node.path) || topPaths.has(node.path) || (hasLevels && b >= 0.35);
          if (wanted) labels.push({ node, s, force: node.path === meta.selected || hits.has(node.path) });
        });
        ctx.globalAlpha = 1;
        labels.sort((a, b) => (b.force ? 1 : 0) - (a.force ? 1 : 0) || b.node.degree - a.node.degree);
        const placed = [];
        labels.forEach(item => {
          const label = shortText(item.node.title, 18);
          const width = ctx.measureText(label).width;
          const box = { x: item.s.x + 7, y: item.s.y - 10, w: width + 4, h: 16 };
          if (!item.force && placed.some(rect => !(box.x > rect.x + rect.w || box.x + box.w < rect.x || box.y > rect.y + rect.h || box.y + box.h < rect.y))) return;
          placed.push(box);
          ctx.lineWidth = 3;
          ctx.strokeStyle = palette.surface || palette.base || palette.text;
          ctx.strokeText(label, box.x, item.s.y + 3);
          ctx.fillStyle = palette.text;
          ctx.fillText(label, box.x, item.s.y + 3);
        });
        ctx.globalAlpha = 1;
      }

      function step() {
        const visibleNodes = visible();
        if (!visibleNodes.length) return;
        const visibleSet = new Set(visibleNodes.map(node => node.path));
        const nv = Math.max(alpha, 0.03);
        visibleNodes.forEach(node => { node.vx *= FORCE.FRICTION; node.vy *= FORCE.FRICTION; });
        for (let i = 0; i < visibleNodes.length; i += 1) {
          const a = visibleNodes[i];
          for (let j = i + 1; j < visibleNodes.length; j += 1) {
            const b = visibleNodes[j];
            let dx = b.x - a.x;
            let dy = b.y - a.y;
            let dist2 = dx * dx + dy * dy;
            if (dist2 < 0.01) {
              const angle = (i * 31 + j * 17) * 0.61803398875;
              dx = Math.cos(angle) * 0.5;
              dy = Math.sin(angle) * 0.5;
              dist2 = 0.25;
            }
            const dist = Math.sqrt(dist2);
            const force = (FORCE.REPULSION / Math.max(dist2, 9)) * nv;
            const ux = dx / dist;
            const uy = dy / dist;
            a.vx -= ux * force;
            a.vy -= uy * force;
            b.vx += ux * force;
            b.vy += uy * force;
            const min = a.r + b.r + FORCE.COLLISION_GAP;
            if (dist < min) {
              const overlap = (min - dist) / dist;
              const aFixed = drag && drag.node === a;
              const bFixed = drag && drag.node === b;
              if (aFixed && !bFixed) {
                b.x += ux * overlap;
                b.y += uy * overlap;
              } else if (bFixed && !aFixed) {
                a.x -= ux * overlap;
                a.y -= uy * overlap;
              } else if (!aFixed && !bFixed) {
                a.x -= ux * overlap * 0.5;
                a.y -= uy * overlap * 0.5;
                b.x += ux * overlap * 0.5;
                b.y += uy * overlap * 0.5;
              }
            }
          }
        }
        edges.forEach(edge => {
          if (!visibleSet.has(edge.from) || !visibleSet.has(edge.to)) return;
          const a = byPath.get(edge.from);
          const b = byPath.get(edge.to);
          if (!a || !b) return;
          const dx = b.x - a.x;
          const dy = b.y - a.y;
          const dist = Math.sqrt(dx * dx + dy * dy) || 0.01;
          const rest = 66 + a.r + b.r;
          const force = FORCE.SPRING * (dist - rest) * 0.045 * nv;
          const ux = dx / dist;
          const uy = dy / dist;
          a.vx += ux * force;
          a.vy += uy * force;
          b.vx -= ux * force;
          b.vy -= uy * force;
        });
        visibleNodes.forEach(node => {
          const ratio = node.degree / maxDegree;
          const pull = FORCE.CENTER * (1 + 2.4 * ratio * ratio + 8 * Math.pow(ratio, 6)) * nv;
          node.vx += (0 - node.x) * pull;
          node.vy += (0 - node.y) * pull;
          if (hub && node.path === hub.path && !(drag && drag.node === node)) {
            node.x *= 0.975;
            node.y *= 0.975;
            node.vx *= 0.55;
            node.vy *= 0.55;
          }
          if (drag && drag.node === node) return;
          const speed = Math.hypot(node.vx, node.vy);
          if (speed > 12) {
            node.vx = (node.vx / speed) * 12;
            node.vy = (node.vy / speed) * 12;
          }
          node.x += node.vx;
          node.y += node.vy;
          node.x = Math.max(-5000, Math.min(5000, node.x));
          node.y = Math.max(-5000, Math.min(5000, node.y));
        });
        nodes.forEach(node => oldPositions.set(node.path, { x: node.x, y: node.y }));
      }

      function frame() {
        raf = 0;
        if (disposed) return;
        if (alpha > FORCE.ALPHA_MIN || drag) {
          step();
          alpha *= FORCE.ALPHA_DECAY;
          draw();
          start();
        } else {
          if (autoFit) {
            autoFit = false;
            fitView();
          }
          draw();
        }
      }

      function start() {
        if (raf || disposed) return;
        raf = requestAnimationFrame(frame);
      }

      function hitTest(clientX, clientY) {
        const rect = canvas.getBoundingClientRect();
        const x = clientX - rect.left;
        const y = clientY - rect.top;
        let best = null;
        let bestDistance = Infinity;
        visible().forEach(node => {
          const p = toScreen(node);
          const distance = Math.hypot(x - p.x, y - p.y);
          if (distance <= Math.max(9, p.r + 2) && distance < bestDistance) {
            best = node;
            bestDistance = distance;
          }
        });
        return best;
      }

      function toWorld(clientX, clientY) {
        const rect = canvas.getBoundingClientRect();
        return { x: (clientX - rect.left - transform.x) / transform.k, y: (clientY - rect.top - transform.y) / transform.k };
      }

      function onPointerDown(event) {
        if (event.button !== undefined && event.button !== 0) return;
        autoFit = false;
        try { canvas.setPointerCapture(event.pointerId); } catch (err) { /* ignore */ }
        const node = hitTest(event.clientX, event.clientY);
        if (node) {
          drag = { node, moved: false };
          alpha = 1;
          start();
        } else {
          pan = { x: event.clientX, y: event.clientY, tx: transform.x, ty: transform.y, moved: false };
        }
      }

      function onPointerMove(event) {
        if (drag) {
          const world = toWorld(event.clientX, event.clientY);
          const dx = world.x - drag.node.x;
          const dy = world.y - drag.node.y;
          if (Math.abs(dx) + Math.abs(dy) > 0.8) drag.moved = true;
          drag.node.x = world.x;
          drag.node.y = world.y;
          drag.node.vx = 0;
          drag.node.vy = 0;
          alpha = 1;
          oldPositions.set(drag.node.path, { x: drag.node.x, y: drag.node.y });
          start();
          return;
        }
        if (pan) {
          const dx = event.clientX - pan.x;
          const dy = event.clientY - pan.y;
          if (Math.abs(dx) + Math.abs(dy) > 0.8) pan.moved = true;
          transform.x = pan.tx + dx;
          transform.y = pan.ty + dy;
          transformRef.current = transform;
          draw();
          return;
        }
        const node = hitTest(event.clientX, event.clientY);
        const next = node ? node.path : null;
        if (next !== meta.hover) {
          meta.hover = next;
          draw();
        }
        canvas.style.cursor = node ? 'pointer' : 'grab';
      }

      function finishPointer(event, cancelled) {
        if (drag) {
          const moved = drag.moved;
          const node = drag.node;
          drag = null;
          alpha = 1;
          start();
          if (!cancelled && !moved) {
            meta.selected = node.path;
            setSelected(node.path);
          }
        } else if (pan) {
          const moved = pan.moved;
          pan = null;
          if (!cancelled && !moved) {
            meta.selected = null;
            setSelected(null);
          }
          draw();
        }
        try { canvas.releasePointerCapture(event.pointerId); } catch (err) { /* ignore */ }
      }

      function onPointerUp(event) { finishPointer(event, false); }
      function onPointerCancel(event) { finishPointer(event, true); }

      function onPointerLeave() {
        if (meta.hover !== null) { meta.hover = null; draw(); }
        canvas.style.cursor = 'grab';
      }

      function onWheel(event) {
        event.preventDefault();
        autoFit = false;
        const rect = canvas.getBoundingClientRect();
        const px = event.clientX - rect.left;
        const py = event.clientY - rect.top;
        const factor = Math.exp(-event.deltaY * 0.0015);
        const next = Math.max(0.12, Math.min(4, transform.k * factor));
        if (next === transform.k) return;
        const worldX = (px - transform.x) / transform.k;
        const worldY = (py - transform.y) / transform.k;
        transform.k = next;
        transform.x = px - worldX * next;
        transform.y = py - worldY * next;
        transformRef.current = transform;
        draw();
      }

      function onDoubleClick(event) {
        autoFit = false;
        const node = hitTest(event.clientX, event.clientY);
        if (node) {
          meta.selected = node.path;
          setSelected(node.path);
        } else {
          fitView();
          draw();
        }
      }

      function refreshTheme() {
        palette = readPalette(canvas);
        draw();
      }

      function resize() {
        const wrap = wrapRef.current;
        if (!wrap) return;
        const rect = wrap.getBoundingClientRect();
        cssW = Math.max(260, Math.floor(rect.width || 960));
        cssH = 500;
        dpr = Math.min(2, window.devicePixelRatio || 1);
        canvas.width = Math.max(1, Math.round(cssW * dpr));
        canvas.height = Math.max(1, Math.round(cssH * dpr));
        canvas.style.width = '100%';
        canvas.style.height = cssH + 'px';
        ctx = canvas.getContext('2d');
        if (ctx) ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        if (!fitted) {
          fitView();
          fitted = true;
        }
        draw();
      }

      canvas.addEventListener('pointerdown', onPointerDown);
      canvas.addEventListener('pointermove', onPointerMove);
      canvas.addEventListener('pointerup', onPointerUp);
      canvas.addEventListener('pointercancel', onPointerCancel);
      canvas.addEventListener('pointerleave', onPointerLeave);
      canvas.addEventListener('wheel', onWheel, { passive: false });
      canvas.addEventListener('dblclick', onDoubleClick);
      canvas.style.touchAction = 'none';
      canvas.style.cursor = 'grab';
      apiRef.current = { redraw: draw, fit: () => { fitView(); draw(); } };
      resize();
      alpha = 0.9;
      start();

      let resizeObserver = null;
      if (typeof ResizeObserver !== 'undefined') {
        resizeObserver = new ResizeObserver(() => resize());
        resizeObserver.observe(wrapRef.current);
      } else {
        window.addEventListener('resize', resize);
      }
      let themeObserver = null;
      if (typeof MutationObserver !== 'undefined') {
        themeObserver = new MutationObserver(refreshTheme);
        themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['class', 'style', 'data-theme', 'data-color-mode'] });
        themeObserver.observe(document.body, { attributes: true, attributeFilter: ['class', 'style', 'data-theme', 'data-color-mode'] });
      }
      const media = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-color-scheme: dark)') : null;
      if (media && media.addEventListener) media.addEventListener('change', refreshTheme);

      return () => {
        disposed = true;
        if (raf) cancelAnimationFrame(raf);
        canvas.removeEventListener('pointerdown', onPointerDown);
        canvas.removeEventListener('pointermove', onPointerMove);
        canvas.removeEventListener('pointerup', onPointerUp);
        canvas.removeEventListener('pointercancel', onPointerCancel);
        canvas.removeEventListener('pointerleave', onPointerLeave);
        canvas.removeEventListener('wheel', onWheel);
        canvas.removeEventListener('dblclick', onDoubleClick);
        if (resizeObserver) resizeObserver.disconnect(); else window.removeEventListener('resize', resize);
        if (themeObserver) themeObserver.disconnect();
        if (media && media.removeEventListener) media.removeEventListener('change', refreshTheme);
        apiRef.current = null;
      };
    }, [data]);

    const selectedNode = selected ? data.nodes.find(node => node.path === selected) : null;
    const neighborMap = new Map();
    if (selected) {
      data.edges.forEach(edge => {
        if (edge.from === selected) neighborMap.set(edge.to, true);
        if (edge.to === selected) neighborMap.set(edge.from, true);
      });
    }
    const neighbors = Array.from(neighborMap.keys()).map(path => data.nodes.find(node => node.path === path)).filter(Boolean);
    const typeColor = type => type === 'concept' ? T.accent : type === 'source' ? T.green : T.amber;

    if (!data.nodes.length) {
      return h(Card, null,
        h(CardHeader, { eyebrow: '关系图', title: '知识库星图', subtitle: '当前快照没有可绘制的关系边（' + ((snap && snap.nodes) || []).length + ' 个节点未连接）' }),
        h('div', { style: { fontSize: 12, opacity: 0.65, padding: '18px 0', textAlign: 'center' } }, '暂无可绘制节点'));
    }

    return h('div', { style: { display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'flex-start', minWidth: 0 } },
      h(Card, { style: { flex: '2 1 560px', minWidth: 0 } },
        h('div', { style: { display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'flex-start' } },
          h('div', { style: { minWidth: 0, flex: '1 1 220px' } },
            h('div', { style: { fontSize: 10.5, letterSpacing: 0.8, opacity: 0.55, marginBottom: 3 } }, '关系图 · FORCE GRAPH'),
            h('div', { style: { fontWeight: 650, fontSize: 14 } }, '知识库星图'),
            h('div', { style: { fontSize: 11, opacity: 0.65, marginTop: 3, lineHeight: 1.5 } },
              '节点 ' + data.nodes.length + (data.connectedCount > data.nodes.length ? ' / ' + data.connectedCount + ' 已连接' : '') + ' · 边 ' + data.edges.length
              + (data.isolated ? ' · 孤立节点 ' + data.isolated + ' 个未绘制' : '') + ' · 拖动节点 / 滚轮缩放 / 双击空白适应')),
          h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' } },
            h('input', {
              value: query, onChange: event => setQuery(event.target.value), placeholder: '搜索节点标题 / 路径', 'aria-label': '搜索星图节点',
              style: { width: 170, padding: '5px 8px', borderRadius: 8, border: '1px solid ' + T.border, background: T.surface2, color: 'inherit', font: 'inherit', fontSize: 12 },
            }),
            h('select', {
              value: String(localDepth), onChange: event => setLocalDepth(Number(event.target.value)), 'aria-label': '局部层数',
              style: { padding: '5px 8px', borderRadius: 8, border: '1px solid ' + T.border, background: T.surface2, color: 'inherit', font: 'inherit', fontSize: 12 },
            },
              h('option', { value: '0' }, '全部节点'),
              [1, 2, 3, 4, 5].map(depth => h('option', { key: depth, value: String(depth) }, '局部 ' + depth + ' 层'))),
            h(ActionButton, { label: '适应窗口', onClick: () => { if (apiRef.current) apiRef.current.fit(); }, small: true }))),
        h('div', { ref: wrapRef, style: { border: '1px solid ' + T.border, borderRadius: 10, background: T.surface, overflow: 'hidden' } },
          h('canvas', {
            ref: canvasRef, tabIndex: 0, role: 'img',
            'aria-label': '知识库星图：可拖动节点、滚轮缩放、点击节点查看详情、双击空白适应窗口',
            onKeyDown: event => {
              if (event.key === 'Escape') {
                metaRef.current.selected = null;
                setSelected(null);
                if (apiRef.current) apiRef.current.redraw();
              }
            },
            style: { display: 'block', width: '100%', height: '500px', minWidth: '260px', touchAction: 'none', outline: 'none' },
          })),
        h('div', { style: { display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center', fontSize: 11, opacity: 0.72 } },
          [['概念', T.accent], ['来源', T.green], ['其他', T.amber]].map(([label, color]) => h('span', { key: label, style: { display: 'inline-flex', alignItems: 'center', gap: 5 } },
            h('span', { style: { display: 'inline-block', width: 8, height: 8, borderRadius: 99, background: color } }), label)),
          h('span', { style: { opacity: 0.75 } }, '点击节点查看详情 · 拖动节点重排 · 拖动空白平移 · 滚轮缩放 · 双击空白适应'))),
      selectedNode ? h(Card, { style: { flex: '1 1 260px', minWidth: 240 } },
        h(CardHeader, {
          eyebrow: '选中节点', title: selectedNode.title || selectedNode.name || selectedNode.path, subtitle: selectedNode.path,
          badge: h(Chip, { color: typeColor(selectedNode.type) }, selectedNode.type || 'other'),
          actions: h(ActionButton, {
            label: '清除选择', small: true, onClick: () => {
              metaRef.current.selected = null;
              setSelected(null);
              if (apiRef.current) apiRef.current.redraw();
            },
          }),
        }),
        h('div', { style: { display: 'flex', gap: 12, flexWrap: 'wrap', fontSize: 12, opacity: 0.8 } },
          h('span', null, '出链 ' + (selectedNode.out === undefined ? '—' : selectedNode.out)),
          h('span', null, '入链 ' + (selectedNode.in === undefined ? '—' : selectedNode.in)),
          h('span', null, '度 ' + (selectedNode.degree === undefined ? '—' : selectedNode.degree))),
        h(NoteLink, { root, path: selectedNode.path }),
        neighbors.length ? h('div', null,
          h('div', { style: { fontSize: 11, opacity: 0.6, marginBottom: 5 } }, '邻接节点（' + neighbors.length + '）'),
          h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap' } },
            neighbors.slice(0, 16).map(node => h(ActionButton, {
              key: node.path, label: shortText(node.title || node.name, 16), small: true,
              onClick: () => { metaRef.current.selected = node.path; setSelected(node.path); if (apiRef.current) apiRef.current.redraw(); },
            })))) : h('div', { style: { fontSize: 11, opacity: 0.6 } }, '无邻接节点')) : null);
  }

  function HealthView({ snap, section: sectionProp, onSection, onRefresh }) {
    const root = snap && snap.root;
    const health = (snap && snap.health) || {};
    const statOf = (key, rows) => ((snap && snap.stats && typeof snap.stats[key] === 'number') ? snap.stats[key] : rows.length);
    const sections = [
      { key: 'red_links', label: '红链', cap: 100, rows: health.red_links || [], color: T.red, render: row => h('span', null, h(NoteLink, { root, path: row.from }), ' → [[' + row.target + ']]') },
      { key: 'duplicates', label: '重名页', cap: 50, rows: health.duplicates || [], color: T.amber, render: row => h('span', null, row.name + ' × ' + row.paths.length + '：', row.paths.map((p, i) => h('span', { key: i }, i ? '、' : '', h(NoteLink, { root, path: p, label: p })))) },
      { key: 'index_missing', label: '未进 index.md', cap: 50, rows: health.index_missing || [], color: T.accent, render: row => h(NoteLink, { root, path: row }) },
      { key: 'orphans', label: '孤儿页', cap: 50, rows: health.orphans || [], color: T.green, render: row => h(NoteLink, { root, path: row }) },
    ];
    const [internalSection, setInternalSection] = useState('red_links');
    const section = sectionProp || internalSection;
    const setSection = onSection || setInternalSection;
    const active = sections.find(item => item.key === section) || sections[0];
    const total = sections.reduce((sum, item) => sum + statOf(item.key, item.rows), 0);
    return h('div', { style: { display: 'grid', gap: 12 } },
      h(Card, null,
        h(CardHeader, {
          eyebrow: '体检', title: '知识库体检', subtitle: '按类别查看；快照只保留有限条目，完整数据以 Lint 为准。',
          badge: h(Chip, { color: total ? T.amber : T.green }, total ? '发现 ' + total + ' 项' : '全部通过'),
          actions: onRefresh ? h(ActionButton, { label: '重新扫描', onClick: onRefresh, small: true }) : null,
        }),
        h('div', { style: { fontSize: 11, opacity: 0.62, lineHeight: 1.6 } }, '点击分类卡切换下方明细；每条可打开对应笔记。')),
      h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 10 } },
        sections.map(item => h(Card, {
          key: item.key, onClick: () => setSection(item.key),
          style: {
            padding: 12, gap: 4, borderColor: section === item.key ? item.color : T.border,
            background: section === item.key ? T.surface2 : T.surface,
          },
        },
          h('div', { style: { fontSize: 11, opacity: 0.65 } }, item.label),
          h('div', { style: { fontSize: 22, fontWeight: 650, lineHeight: 1.1, color: item.color } }, statOf(item.key, item.rows)),
          h('div', { style: { fontSize: 11, color: section === item.key ? T.accent : 'inherit', opacity: section === item.key ? 0.9 : 0.55 } }, section === item.key ? '正在查看' : '查看列表 →')))),
      h(Card, null,
        h(CardHeader, {
          title: active.label + '（' + statOf(active.key, active.rows) + '）',
          subtitle: '快照最多保留 ' + active.cap + ' 条',
          badge: h(Chip, { color: active.color }, '问题 ' + statOf(active.key, active.rows)),
        }),
        active.rows.length
          ? h('div', { style: { maxHeight: 520, overflow: 'auto', fontSize: 12, lineHeight: 1.9, paddingRight: 4 } },
            active.rows.map((row, i) => h('div', { key: i, style: { display: 'flex', gap: 8, padding: '3px 0', borderBottom: '1px solid ' + T.border } },
              h('span', { style: { opacity: 0.4, minWidth: 26, fontSize: 11 } }, String(i + 1).padStart(2, '0')),
              h('span', { style: { minWidth: 0, overflowWrap: 'anywhere' } }, active.render(row)))))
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

  function PartsTab({ onChanged, refreshTick }) {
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

    useEffect(() => {
      if (!refreshTick) return;
      load(category, query).catch(e => { if (alive.current) setError(String(e?.message || e)); });
    }, [refreshTick]);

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
    const statusChip = part => part.locked
      ? h(Chip, { color: T.amber }, '核心 · 锁定')
      : part.installed
        ? (part.enabled ? h(Chip, { color: T.green }, '已启用') : h(Chip, { color: T.muted }, '已停用'))
        : h(Chip, { color: T.muted }, '未安装');
    const dependencyText = dep => dep.name + ' (' + dep.id + ') ' + (dep.constraint || '*') + ' · '
      + (dep.satisfied && dep.installed && dep.enabled ? '已满足' : dep.installed ? (dep.enabled ? '版本不满足' : '已停用') : '未安装');

    return h('div', { style: { display: 'grid', gap: 12 } },
      h(Card, null,
        h(CardHeader, {
          eyebrow: '模块管理', title: '零件库', subtitle: '仅安装并启用的视图才注册页签；后端动作按零件启停按需加载。',
          badge: data ? h(Chip, { color: T.green }, data.enabled_count + ' / ' + data.catalog_count + ' 已启用') : h(Chip, null, '加载中…'),
        }),
        data ? h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))', gap: 8 } },
          h(MiniStat, { label: '已安装', value: data.installed_count }),
          h(MiniStat, { label: '已启用', value: data.enabled_count, color: T.green }),
          h(MiniStat, { label: '总零件', value: data.catalog_count }),
          h(MiniStat, { label: '可安装', value: Math.max(0, (data.catalog_count || 0) - (data.installed_count || 0)) })) : null,
        data ? h('div', { style: { height: 6, borderRadius: 3, background: T.surface2, overflow: 'hidden' } },
          h('div', { style: { width: (100 * data.enabled_count / Math.max(1, data.catalog_count)) + '%', height: '100%', background: T.green, borderRadius: 3 } })) : h('div', { style: { fontSize: 12, opacity: 0.65 } }, '读取零件状态…')),
      h(Card, null,
        h(CardHeader, {
          eyebrow: '筛选', title: '查找零件', subtitle: '分类 + 关键词 + 安装状态',
          badge: h(Chip, null, allParts.length ? parts.length + ' / ' + allParts.length + ' 个' : '…'),
        }),
        h('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' } },
          h('select', {
            value: category, 'aria-label': '零件分类',
            onChange: event => { const value = event.target.value; setCategory(value); applyFilter(value, query); },
            style: { padding: '5px 8px', borderRadius: 8, border: '1px solid ' + T.border, background: T.surface2, color: 'inherit', font: 'inherit', fontSize: 12 },
          },
            h('option', { value: '' }, '全部分类'),
            categories.map(item => h('option', { key: item, value: item }, item))),
          h('input', {
            value: query, onChange: event => setQuery(event.target.value),
            placeholder: '关键词检索：名称 / 功能 / 依赖', 'aria-label': '检索零件',
            style: { flex: 1, minWidth: 180, padding: '5px 8px', borderRadius: 8, border: '1px solid ' + T.border, background: T.surface2, color: 'inherit', font: 'inherit', fontSize: 12 },
          }),
          h(ActionButton, { label: '检索', onClick: () => applyFilter(category, query), tone: 'accent' })),
        h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', fontSize: 11 } },
          h('span', { style: { opacity: 0.6 } }, '状态筛选'),
          [['all', '全部'], ['installed', '已安装'], ['missing', '未安装']].map(([id, label]) => h('button', {
            key: id, type: 'button', onClick: () => setStatusFilter(id),
            style: {
              padding: '3px 10px', borderRadius: 12, cursor: 'pointer', font: 'inherit', fontSize: 11,
              border: '1px solid ' + (statusFilter === id ? T.accent : T.border), background: statusFilter === id ? T.surface2 : 'transparent',
              color: statusFilter === id ? T.accent : 'inherit', fontWeight: statusFilter === id ? 600 : 400,
            },
          }, label)))),
      error ? h(AlertCard, { tone: 'warn', title: '提示' }, error) : null,
      notice ? h(AlertCard, { tone: 'ok', title: '完成' }, notice) : null,
      cascade ? h(AlertCard, { tone: 'warn', title: '依赖影响确认' },
        h('div', null, '受影响或被依赖的零件：' + cascade.dependents.join('、')),
        cascade.suggestion ? h('div', { style: { opacity: 0.8, marginTop: 4 } }, '建议：' + cascade.suggestion) : null,
        h('div', { style: { marginTop: 8 } }, h(ActionButton, {
          label: cascade.action === 'remove' ? '连同依赖方一起移除' : '连同依赖方一起停用',
          onClick: () => doAction(cascade.action, { id: cascade.id, name: cascade.name }, true), disabled: !!busy, tone: 'danger', small: true,
        }))) : null,
      data === null
        ? h(Card, null, h('div', { style: { fontSize: 12, opacity: 0.65 } }, '读取零件目录…'))
        : parts.length
          ? h('div', { style: { display: 'grid', gap: 12 } }, parts.map(part => h(Card, { key: part.id, style: { opacity: part.installed ? 1 : 0.92 } },
            h(CardHeader, {
              eyebrow: part.category, title: part.name,
              subtitle: part.id + ' · v' + part.version + (part.entry ? ' · ' + part.entry : ''),
              badge: h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap' } }, statusChip(part), h(Chip, null, part.category)),
            }),
            h('div', { style: { fontSize: 12, opacity: 0.85, lineHeight: 1.6 } }, part.description),
            h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 8 } },
              h(MiniStat, { label: '依赖', value: (part.dependencies || []).length, hint: (part.dependencies || []).length ? '见下方依赖列表' : '无依赖' }),
              h(MiniStat, {
                label: '状态', value: part.locked ? '核心锁定' : part.installed ? (part.enabled ? '已启用' : '已停用') : '未安装',
                color: part.locked ? T.amber : part.installed && part.enabled ? T.green : T.muted,
              }),
              h(MiniStat, { label: '版本', value: 'v' + part.version, hint: part.entry || '' })),
            h('div', { style: { fontSize: 11, opacity: 0.75, lineHeight: 1.7, overflowWrap: 'anywhere' } },
              '依赖：' + ((part.dependencies || []).length ? part.dependencies.map(dependencyText).join('；') : '无')),
            h(ActionRow, { style: { justifyContent: 'space-between' } },
              h('div', { style: { fontSize: 11, opacity: 0.55 } }, part.locked ? '核心零件，不可移除 / 停用' : (part.installed ? (part.enabled ? '当前启用中' : '当前已停用') : '尚未安装')),
              h(ActionRow, null,
                !part.installed ? h(ActionButton, { label: '安装', onClick: () => doAction('install', part), disabled: !!busy, tone: 'accent' }) : null,
                part.installed && !part.enabled ? h(ActionButton, { label: '启用', onClick: () => doAction('enable', part), disabled: !!busy, tone: 'accent' }) : null,
                part.installed && part.enabled && !part.locked ? h(ActionButton, { label: '停用', onClick: () => doAction('disable', part), disabled: !!busy }) : null,
                part.installed && !part.locked ? h(ActionButton, { label: '移除', onClick: () => doAction('remove', part), disabled: !!busy, tone: 'danger' }) : null)))))
          : h(EmptyCard, { title: '没有匹配的零件', hint: '调整分类或状态筛选，或清空关键词后重试。' }),
      h('div', { style: { fontSize: 11, opacity: 0.6, lineHeight: 1.6 } },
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
    const [stage, setStage] = useState('search');
    const [copied, setCopied] = useState('');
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
        setDissection(null); setPlan(null); setDraft(''); setCopied('');
        return devourGet('action=search&provider=' + provider + '&query=' + encodeURIComponent(query.trim()) + '&limit=10')
          .then(j => { if (alive.current) { setResults(j.results || []); setStage('search'); } return loadLedger(); });
      });
    };

    const doDissect = item => {
      run('dissect', () => {
        setPlan(null); setDraft(''); setCopied('');
        const payload = item.source === 'local'
          ? { action: 'dissect', target: item.path }
          : { action: 'dissect', repo: item.full_name };
        return devourPost(payload).then(j => {
          if (!alive.current) return;
          setDissection(j);
          const sel = {};
          (j.suggested_selection || []).forEach(id => { sel[id] = true; });
          setSelected(sel);
          setStage('dissect');
          return loadLedger();
        });
      });
    };

    const toggle = id => setSelected(prev => Object.assign({}, prev, { [id]: !prev[id] }));
    const setAllParts = value => {
      if (!dissection) return;
      const sel = {};
      (dissection.parts || []).forEach(part => { sel[part.id] = value; });
      setSelected(sel);
    };

    const doPlan = () => {
      if (!dissection) return;
      const parts = Object.keys(selected).filter(id => selected[id]);
      if (!parts.length) { setError('至少选择一个零件'); return; }
      run('plan', () => {
        setDraft(''); setCopied('');
        return devourPost({ action: 'plan', target: dissection.target, parts: parts }).then(j => {
          if (alive.current) { setPlan(j); setStage('plan'); }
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
      if (alive.current) { setDraft(j.markdown || ''); setStage('draft'); setCopied(''); }
    }));

    const copyDraft = () => {
      if (!draft) return;
      if (typeof navigator !== 'undefined' && navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(draft).then(() => { setCopied('已复制到剪贴板'); }).catch(() => { setCopied('复制失败，请手动选择文本'); });
      } else {
        setCopied('当前环境不支持剪贴板，请手动选择文本');
      }
    };

    const busyLabel = busy ? ({
      search: '搜索中…', dissect: '拆解中…', plan: '生成计划…', record: '记录中…', draft: '生成草案…', ledger: '刷新账本…',
    }[busy] || busy) : '空闲';
    const statusColor = error ? T.red : busy ? T.amber : T.green;
    const selectedCount = Object.keys(selected).filter(id => selected[id]).length;
    const kinds = (summary && summary.by_kind) || {};

    const stageItems = [
      { id: 'search', label: '搜索候选', count: results.length, hint: 'GitHub / 本机' },
      { id: 'dissect', label: '拆解', count: dissection ? (((dissection.stats || {}).parts) || 0) : 0, hint: dissection ? dissection.name : '未选择' },
      { id: 'plan', label: '复刻计划', count: plan && plan.plan ? ((plan.plan.steps || []).length) : 0, hint: plan ? '仅 staging' : '未生成' },
      { id: 'ledger', label: '进化账本', count: summary ? summary.total : events.length, hint: '记录与经验' },
      { id: 'draft', label: '知识库草案', count: draft ? 1 : 0, hint: draft ? '可复制' : '未生成' },
    ];

    const renderSearch = () => h('div', { style: { display: 'grid', gap: 12, minWidth: 0 } },
      h(Card, null,
        h(CardHeader, {
          eyebrow: '1 · 搜索', title: '搜索候选插件', subtitle: 'GitHub 插件库 / 本机已装插件；搜索只取公开元数据。',
          badge: results.length ? h(Chip, { color: T.accent }, results.length + ' 个候选') : null,
        }),
        h('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' } },
          h('select', {
            value: provider, 'aria-label': '搜索来源', onChange: event => setProvider(event.target.value),
            style: { padding: '5px 8px', borderRadius: 8, border: '1px solid ' + T.border, background: T.surface2, color: 'inherit', font: 'inherit', fontSize: 12 },
          },
            h('option', { value: 'github' }, 'GitHub 插件库'),
            h('option', { value: 'local' }, '本机已装插件')),
          h('input', {
            value: query, onChange: event => setQuery(event.target.value), placeholder: '关键词或功能描述，如 "知识库 搜索"', 'aria-label': '搜索关键词',
            style: { flex: 1, minWidth: 180, padding: '5px 8px', borderRadius: 8, border: '1px solid ' + T.border, background: T.surface2, color: 'inherit', font: 'inherit', fontSize: 12 },
          }),
          h(ActionButton, { label: busy === 'search' ? '搜索中…' : '搜索', onClick: doSearch, disabled: !!busy, tone: 'accent' })),
        h('div', { style: { fontSize: 11, opacity: 0.58, lineHeight: 1.6 } }, '搜索后点击候选卡片的“拆解”，查看界面结构、组件与交互要点。')),
      results.length
        ? h('div', { style: { display: 'grid', gap: 10 } }, results.map((item, index) => h(Card, { key: (item.full_name || item.path || 'item') + index },
          h(CardHeader, {
            eyebrow: item.source === 'local' ? '本机插件' : 'GitHub 插件',
            title: item.full_name || item.path || '(unknown)',
            badge: h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap' } },
              h(Chip, null, '★ ' + (item.stars || 0)),
              h(Chip, null, '许可证 ' + (item.license || '未知'))),
          }),
          h('div', { style: { fontSize: 12, opacity: 0.82, lineHeight: 1.65 } }, item.description || '(无描述)'),
          (item.risks && item.risks.length) ? h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap' } },
            item.risks.map(risk => h(Chip, { key: risk, color: T.amber }, '风险 · ' + risk))) : null,
          h(ActionRow, { style: { justifyContent: 'space-between' } },
            h('div', { style: { fontSize: 11, opacity: 0.55 } }, '候选 #' + String(index + 1)),
            h(ActionButton, { label: busy === 'dissect' ? '拆解中…' : '拆解', onClick: () => doDissect(item), disabled: !!busy, tone: 'accent' })))))
        : h(EmptyCard, { title: '尚无候选', hint: '输入功能描述并搜索；也可以切换到本机已装插件。' }));

    const renderDissect = () => {
      if (!dissection) {
        return h(EmptyCard, {
          title: '尚未拆解', hint: '先在“搜索候选”里找到插件并点击“拆解”。',
          action: h(ActionButton, { label: '去搜索', onClick: () => setStage('search'), tone: 'accent' }),
        });
      }
      const stats = dissection.stats || {};
      const partsList = dissection.parts || [];
      return h('div', { style: { display: 'grid', gap: 12, minWidth: 0 } },
        h(Card, null,
          h(CardHeader, {
            eyebrow: '2 · 拆解', title: dissection.name + (dissection.version ? '@' + dissection.version : ''),
            subtitle: dissection.target || '', badge: h(Chip, { color: T.green }, '许可证 ' + (dissection.license || '未知')),
            actions: h(ActionButton, { label: '返回搜索', small: true, onClick: () => setStage('search') }),
          }),
          h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(100px, 1fr))', gap: 8 } },
            h(MiniStat, { label: '零件', value: stats.parts }),
            h(MiniStat, { label: '工具', value: stats.tools }),
            h(MiniStat, { label: '槽位', value: stats.slots }),
            h(MiniStat, { label: '路由', value: stats.routes }),
            h(MiniStat, { label: '配置', value: stats.config })),
          (dissection.risks && dissection.risks.length) ? h(AlertCard, { tone: 'warn', title: '风险' }, dissection.risks.join(', ')) : null,
          h(ActionRow, { style: { justifyContent: 'space-between' } },
            h('div', { style: { fontSize: 12, fontWeight: 600 } }, '选择要复刻的零件（' + selectedCount + ' / ' + partsList.length + '）'),
            h(ActionRow, null,
              h(ActionButton, { label: '全选', small: true, onClick: () => setAllParts(true) }),
              h(ActionButton, { label: '清空', small: true, onClick: () => setAllParts(false) }))),
          partsList.length ? h('div', { style: { display: 'grid', gap: 6, maxHeight: 360, overflow: 'auto' } },
            partsList.map(part => h('label', {
              key: part.id,
              style: {
                display: 'flex', gap: 8, alignItems: 'flex-start', fontSize: 11.5, padding: '7px 9px', lineHeight: 1.55,
                border: '1px solid ' + (selected[part.id] ? T.accent : T.border), borderRadius: 8,
                background: selected[part.id] ? T.surface2 : 'transparent', cursor: 'pointer',
              },
            },
              h('input', { type: 'checkbox', checked: !!selected[part.id], onChange: () => toggle(part.id) }),
              h('span', { style: { minWidth: 0, overflowWrap: 'anywhere' } },
                h('b', null, '[' + part.kind + '] ' + part.name),
                h('span', { style: { opacity: 0.65 } }, ' — ' + part.file + ':' + part.line)))))
            : h('div', { style: { fontSize: 11, opacity: 0.7 } }, '未识别到工具/槽位/路由/配置零件；该仓库可能不是 DSH 插件。'),
          h(ActionRow, { style: { justifyContent: 'space-between' } },
            h('div', { style: { fontSize: 11, opacity: 0.58, lineHeight: 1.6 } }, '计划只写入隔离 staging；不改生产代码。'),
            h(ActionButton, {
              label: busy === 'plan' ? '生成中…' : '生成复刻计划', onClick: doPlan,
              disabled: !partsList.length || !selectedCount || !!busy, tone: 'accent',
            }))));
    };

    const renderPlan = () => {
      if (!plan) {
        return h(EmptyCard, {
          title: '尚未生成复刻计划', hint: '先在“拆解”里选择零件并生成计划。',
          action: h(ActionButton, { label: '去拆解', onClick: () => setStage('dissect'), tone: 'accent' }),
        });
      }
      const planBody = plan.plan || {};
      return h(Card, null,
        h(CardHeader, {
          eyebrow: '3 · 计划', title: '复刻计划', subtitle: '仅生成隔离 staging 草案；仍需 code-review-sandbox 的 CI + CodeQL 才能落地。',
          badge: h(Chip, { color: T.amber }, '未改动生产代码'),
          actions: h(ActionButton, { label: '返回拆解', small: true, onClick: () => setStage('dissect') }),
        }),
        (planBody.warnings || []).length ? h('div', { style: { display: 'grid', gap: 6 } },
          (planBody.warnings || []).map((warning, index) => h(AlertCard, { key: index, tone: 'warn', title: '注意' }, warning))) : null,
        h('ol', { style: { fontSize: 12, margin: '4px 0', paddingLeft: 20, lineHeight: 1.75 } },
          (planBody.steps || []).map(step => h('li', { key: step.id, style: { marginBottom: 3 } }, h('b', null, step.title), '：' + step.detail))),
        h('div', { style: { fontSize: 11, opacity: 0.65, lineHeight: 1.7, overflowWrap: 'anywhere' } }, 'staging：' + ((plan.staging && plan.staging.staging_dir) || '')),
        h('div', { style: { fontSize: 11, opacity: 0.65, lineHeight: 1.7 } }, '检查项：' + ((planBody.checks || []).join('；') || '无')));
    };

    const renderLedger = () => h('div', { style: { display: 'grid', gap: 12, minWidth: 0 } },
      h(Card, null,
        h(CardHeader, {
          eyebrow: '4 · 账本', title: '进化账本', subtitle: '最近事件与经验；仅本地隔离数据。',
          badge: summary ? h(Chip, { color: T.accent }, '事件 ' + summary.total) : null,
          actions: h(ActionRow, null,
            h(ActionButton, { label: busy === 'ledger' ? '刷新中…' : '刷新', small: true, onClick: () => run('ledger', loadLedger), disabled: !!busy }),
            h(ActionButton, { label: busy === 'draft' ? '生成中…' : '生成知识库草案', small: true, onClick: doDraft, disabled: !!busy, tone: 'accent' })),
        }),
        summary ? h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(95px, 1fr))', gap: 8 } },
          h(MiniStat, { label: '事件', value: summary.total }),
          h(MiniStat, { label: '搜索', value: kinds.search || 0 }),
          h(MiniStat, { label: '拆解', value: kinds.dissect || 0 }),
          h(MiniStat, { label: '计划', value: kinds.plan || 0 }),
          h(MiniStat, { label: '记录', value: (kinds.apply || 0) + (kinds.rollback || 0) + (kinds.lesson || 0) })) : null,
        h('div', { style: { fontSize: 11, opacity: 0.6 } }, '最近事件'),
        h('div', { style: { maxHeight: 360, overflow: 'auto', border: '1px solid ' + T.border, borderRadius: 10 } },
          events.length ? events.map(ev => {
            const kindColor = { search: T.accent, fetch: T.accent, dissect: T.green, plan: T.amber, lesson: T.amber, record: T.green }[ev.kind] || T.muted;
            const outcomeColor = ev.outcome === 'success' ? T.green : ev.outcome === 'failed' ? T.red : T.muted;
            const when = ev.ts ? new Date(ev.ts).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }) : '';
            return h('div', { key: ev.id, style: { padding: '8px 10px', borderBottom: '1px solid ' + T.border, fontSize: 11 } },
              h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginBottom: 2 } },
                h('span', { style: { display: 'inline-block', width: 6, height: 6, borderRadius: 99, background: kindColor } }),
                h('span', { style: { fontWeight: 600 } }, ev.kind || ''),
                h('span', { style: { opacity: 0.6 } }, when),
                h('span', { style: { color: outcomeColor, border: '1px solid currentColor', borderRadius: 8, padding: '0 5px', fontSize: 10 } }, ev.outcome || 'info')),
              h('div', { style: { opacity: 0.85, overflowWrap: 'anywhere' } }, ev.subject || ''),
              ev.lesson
                ? h('div', { style: { opacity: 0.72, marginTop: 2, lineHeight: 1.55, overflowWrap: 'anywhere' } }, ev.lesson)
                : (ev.summary ? h('div', { style: { opacity: 0.62, marginTop: 2, overflowWrap: 'anywhere' } }, ev.summary) : null));
          }) : h('div', { style: { padding: 10, fontSize: 11, opacity: 0.6 } }, '尚无进化事件'))),
      h(Card, null,
        h(CardHeader, { eyebrow: '记录', title: '记录一次复刻结果', subtitle: 'apply / rollback / lesson，以及 outcome 与经验。' }),
        h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' } },
          h('select', {
            value: recKind, 'aria-label': '记录类型', onChange: event => setRecKind(event.target.value),
            style: { padding: '4px 6px', borderRadius: 8, border: '1px solid ' + T.border, background: T.surface2, color: 'inherit', font: 'inherit', fontSize: 12 },
          },
            h('option', { value: 'apply' }, 'apply'), h('option', { value: 'rollback' }, 'rollback'), h('option', { value: 'lesson' }, 'lesson')),
          h('select', {
            value: recOutcome, 'aria-label': '记录结果', onChange: event => setRecOutcome(event.target.value),
            style: { padding: '4px 6px', borderRadius: 8, border: '1px solid ' + T.border, background: T.surface2, color: 'inherit', font: 'inherit', fontSize: 12 },
          },
            h('option', { value: 'success' }, 'success'), h('option', { value: 'failed' }, 'failed'), h('option', { value: 'planned' }, 'planned')),
          h('input', {
            value: recNotes, onChange: event => setRecNotes(event.target.value), placeholder: '本次复刻结果 / 失败点 / 经验', 'aria-label': '经验备注',
            style: { flex: 1, minWidth: 160, padding: '4px 8px', borderRadius: 8, border: '1px solid ' + T.border, background: T.surface2, color: 'inherit', font: 'inherit', fontSize: 12 },
          }),
          h(ActionButton, { label: busy === 'record' ? '记录中…' : '记录', onClick: doRecord, disabled: !!busy, tone: 'accent' }))));

    const renderDraft = () => h(Card, null,
      h(CardHeader, {
        eyebrow: '5 · 草案', title: '知识库草案', subtitle: '复制给 WorkBuddy 编译；插件不直接写知识库。',
        badge: draft ? h(Chip, { color: T.green }, '已生成') : null,
        actions: h(ActionRow, null,
          h(ActionButton, { label: busy === 'draft' ? '生成中…' : '生成草案', small: true, onClick: doDraft, disabled: !!busy }),
          draft ? h(ActionButton, { label: '复制', small: true, onClick: copyDraft, tone: 'accent' }) : null),
      }),
      draft
        ? h('textarea', {
          readOnly: true, value: draft, rows: 12,
          style: {
            width: '100%', boxSizing: 'border-box', fontSize: 11, fontFamily: 'monospace', lineHeight: 1.6, padding: 9,
            borderRadius: 8, border: '1px solid ' + T.border, background: T.surface2, color: 'inherit',
          },
        })
        : h(EmptyCard, {
          title: '尚未生成草案', hint: '可以从账本或这里生成；生成后可复制给 WorkBuddy。',
          action: h(ActionButton, { label: '生成草案', onClick: doDraft, disabled: !!busy, tone: 'accent' }),
        }),
      copied ? h('div', { style: { fontSize: 11, color: T.green } }, copied) : null);

    const stageContent = stage === 'search' ? renderSearch() : stage === 'dissect' ? renderDissect() : stage === 'plan' ? renderPlan() : stage === 'ledger' ? renderLedger() : renderDraft();

    return h('div', { style: { display: 'grid', gap: 12, minWidth: 0 } },
      h(Card, null,
        h(CardHeader, {
          eyebrow: '吞噬进化工作台', title: '从检索到复刻的工作台', subtitle: '搜索插件库 → 拆解功能 → 生成复刻计划 → 记录经验 → 产出知识库草案；所有产物仅写隔离目录。',
          badge: h(Chip, { color: statusColor }, busyLabel),
          actions: h(ActionButton, { label: busy === 'ledger' ? '刷新中…' : '刷新账本', small: true, onClick: () => run('ledger', loadLedger), disabled: !!busy }),
        })),
      error ? h(AlertCard, { tone: 'danger', title: '操作失败' }, error) : null,
      h('div', { style: { display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'flex-start', minWidth: 0 } },
        h('div', { style: { flex: '0 1 210px', minWidth: 170, display: 'grid', gap: 12 } },
          h(Card, null,
            h(CardHeader, { eyebrow: '工作台', title: '阶段导航', subtitle: '点击切换当前工作区' }),
            h('div', { style: { display: 'grid', gap: 6 } },
              stageItems.map((item, index) => h('button', {
                key: item.id, type: 'button', onClick: () => setStage(item.id),
                style: {
                  display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center', textAlign: 'left',
                  padding: '8px 10px', borderRadius: 9, cursor: 'pointer', font: 'inherit', fontSize: 12, color: 'inherit',
                  border: '1px solid ' + (stage === item.id ? T.accent : T.border),
                  background: stage === item.id ? T.surface2 : 'transparent',
                },
              },
                h('span', { style: { display: 'flex', gap: 6, alignItems: 'center', minWidth: 0 } },
                  h('span', { style: { opacity: 0.5, fontSize: 11 } }, String(index + 1)),
                  h('span', { style: { display: 'flex', flexDirection: 'column', gap: 1, minWidth: 0 } },
                    h('span', { style: { fontWeight: stage === item.id ? 600 : 400, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' } }, item.label),
                    item.hint ? h('span', { style: { fontSize: 10.5, opacity: 0.55, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' } }, item.hint) : null)),
                h(Chip, { color: stage === item.id ? T.accent : undefined }, item.count))))),
          h(Card, { style: { padding: 10 } },
            h('div', { style: { fontSize: 11, opacity: 0.6, lineHeight: 1.65 } },
              '当前来源：' + (dissection ? dissection.name : '—'),
              h('br', null),
              '当前阶段：' + ((stageItems.find(item => item.id === stage) || {}).label || '—'),
              h('br', null),
              '仅 staging / 隔离缓存；不改生产代码。'))),
        h('div', { style: { flex: '1 1 420px', minWidth: 0, display: 'grid', gap: 12 } }, stageContent)),
      h('div', { style: { fontSize: 11, opacity: 0.6, lineHeight: 1.6 } },
        '拆解与复刻计划只写隔离数据目录（账本 / 缓存 / staging），不改生产代码；复刻代码仍需过 code-review-sandbox 的 CI + CodeQL。'));
  }

  function OverviewView({ snap, onNavigate, onRefresh }) {
    const stats = (snap && snap.stats) || {};
    const count = value => typeof value === 'number' ? value : 0;
    const red = count(stats.red_links);
    const orphans = count(stats.orphans);
    const missing = count(stats.index_missing);
    const duplicates = count(stats.duplicates);
    const issues = red + missing + duplicates;
    const nav = (tab, section) => { if (onNavigate) onNavigate(tab, section); };
    const kpis = [
      { label: '页面总数', value: stats.pages, hint: '全部 Markdown 页面', color: T.accent, actionLabel: '关系图', onClick: () => nav('graph') },
      { label: '双向链接', value: stats.edges, hint: '快照中的双链边', color: T.accent, actionLabel: '关系图', onClick: () => nav('graph') },
      { label: '红链', value: red, hint: '指向不存在页面', color: T.red, actionLabel: '查看明细', onClick: () => nav('health', 'red_links') },
      { label: '索引覆盖', value: stats.index_covered, hint: '已进 index.md', color: T.green, actionLabel: '缺失项', onClick: () => nav('health', 'index_missing') },
      { label: '孤儿页', value: orphans, hint: '无入链 / 出链', color: T.amber, actionLabel: '查看孤儿', onClick: () => nav('health', 'orphans') },
      { label: '重名组', value: duplicates, hint: '同名页面', color: T.amber, actionLabel: '查看重名', onClick: () => nav('health', 'duplicates') },
    ];
    return h('div', { style: { display: 'grid', gap: 12 } },
      h(Card, null,
        h(CardHeader, {
          eyebrow: '概览', title: '知识库总览', subtitle: '只读元数据快照 · 仅标题 / 路径 / 链接 / 统计，不含笔记正文。',
          badge: h(Chip, { color: issues ? T.amber : T.green }, issues ? '需关注' : '健康'),
          actions: onRefresh ? h(ActionButton, { label: '重新扫描', onClick: onRefresh, small: true }) : null,
        }),
        h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(100px, 1fr))', gap: 8 } },
          h(MiniStat, { label: '页面', value: stats.pages }),
          h(MiniStat, { label: '链接', value: stats.edges }),
          h(MiniStat, { label: '红链', value: red, color: red ? T.red : T.green }),
          h(MiniStat, { label: '孤儿', value: orphans, color: orphans ? T.amber : T.green }),
          h(MiniStat, { label: '未索引', value: missing, color: missing ? T.accent : T.green }))),
      h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 10 } },
        kpis.map(kpi => h(KpiCard, {
          key: kpi.label, label: kpi.label, value: kpi.value, hint: kpi.hint, color: kpi.color,
          actionLabel: kpi.actionLabel, onClick: kpi.onClick,
        }))),
      h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 12 } },
        h(DistributionCard, { title: '目录分布', data: stats.folders, color: T.accent }),
        h(DistributionCard, { title: '类型分布', data: stats.types, color: T.green }),
        h(DistributionCard, { title: '标签 TOP', data: stats.tags, color: T.amber })));
  }

  function Panel() {
    const [tab, setTab] = useState('overview');
    const [snap, setSnap] = useState(null);
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);
    const [partsList, setPartsList] = useState(null);
    const [partsTick, setPartsTick] = useState(0);
    const [partsError, setPartsError] = useState('');
    const [healthSection, setHealthSection] = useState('red_links');
    const alive = useRef(true);
    const VIEWS = [
      ['overview', '概览', 'view-overview'],
      ['graph', '关系图', 'view-graph'],
      ['health', '体检', 'view-health'],
      ['devour', '吞噬进化', 'view-devour'],
      ['parts', '零件库', 'view-parts'],
    ];
    const load = force => {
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
    (partsList || []).forEach(part => { partsById[part.id] = part; });
    const availableViews = partsList === null
      ? []
      : VIEWS.filter(view => { const part = partsById[view[2]]; return !!(part && part.installed && part.enabled); });
    useEffect(() => {
      if (partsList !== null && availableViews.length && !availableViews.some(view => view[0] === tab)) {
        setTab(availableViews[0][0]);
      }
    }, [partsList]);

    const navigate = (nextTab, section) => {
      if (!availableViews.some(view => view[0] === nextTab)) return;
      setTab(nextTab);
      if (section) setHealthSection(section);
    };
    const stats = (snap && snap.stats) || {};
    const shownError = [error ? ('快照：' + error) : '', partsError ? ('零件：' + partsError) : ''].filter(Boolean).join('；');
    return h('div', { style: { padding: 16, fontFamily: 'inherit', display: 'grid', gap: 12, minWidth: 0 } },
      h(Card, null,
        h('div', { style: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' } },
          h('div', { style: { minWidth: 0 } },
            h('div', { style: { fontSize: 10.5, letterSpacing: 0.8, opacity: 0.55, marginBottom: 2 } }, 'DSH · 本地只读'),
            h('h2', { style: { margin: 0, fontSize: 18 } }, '知识库图谱'),
            h('div', { style: { fontSize: 11, opacity: 0.6, marginTop: 3 } },
              partsList ? ('按需加载：' + availableViews.length + ' 个视图已启用 · 共 ' + partsList.length + ' 个零件') : '读取零件状态…')),
          h(ActionButton, {
            label: loading ? '扫描中…' : '刷新', onClick: () => { load(true); loadParts(); setPartsTick(t => t + 1); },
            disabled: loading, tone: 'accent',
          }))),
      availableViews.length ? h('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap' } },
        availableViews.map(([id, label]) => h('button', {
          key: id, type: 'button', onClick: () => setTab(id),
          style: {
            padding: '6px 12px', borderRadius: 999, cursor: 'pointer', font: 'inherit', fontSize: 12,
            border: '1px solid ' + (tab === id ? T.accent : T.border), background: tab === id ? T.surface2 : 'transparent',
            color: tab === id ? T.accent : 'inherit', fontWeight: tab === id ? 600 : 400,
          },
        }, label))) : null,
      shownError ? h(AlertCard, { tone: 'danger', title: '读取失败' }, shownError) : null,
      partsList === null && !partsError ? h(Card, null, h('div', { style: { fontSize: 12, opacity: 0.65 } }, '读取零件状态…')) : null,
      partsList !== null && !availableViews.length ? h(EmptyCard, {
        title: '当前没有已安装并启用的视图零件',
        hint: '请用 kb_viz_parts 工具安装或启用零件；未安装 / 未启用的视图不会注册页签，也不会占用面板空间。',
      }) : null,
      tab === 'overview' && availableViews.some(view => view[0] === 'overview') ? h(OverviewView, { snap, onNavigate: navigate, onRefresh: () => load(true) }) : null,
      tab === 'graph' && availableViews.some(view => view[0] === 'graph') ? h(StarGraph, { snap }) : null,
      tab === 'health' && availableViews.some(view => view[0] === 'health') ? h(HealthView, { snap, section: healthSection, onSection: setHealthSection, onRefresh: () => load(true) }) : null,
      tab === 'devour' && availableViews.some(view => view[0] === 'devour') ? h(DevourTab) : null,
      tab === 'parts' && availableViews.some(view => view[0] === 'parts') ? h(PartsTab, { onChanged: () => { loadParts(); setPartsTick(t => t + 1); }, refreshTick: partsTick }) : null,
      h('div', { style: { fontSize: 11, opacity: 0.6, marginTop: 0, lineHeight: 1.6 } },
        '只读元数据快照 · 不含笔记正文 · 数据全程本地 · 点击路径在 Obsidian 打开 · 按需加载：仅已安装且启用的视图注册页签'));
  }

  return {
    inject: ['slots'],
    apply(ctx) {
      ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({ name: 'sidebar.panellist', id: PANEL_ID, order: 7, label: () => '知识库图谱' }, Icon));
      ctx.slots.inject('main', () => ctx.slots.register({ name: 'main', key: PANEL_ID }, Panel));
    },
  };
}});
