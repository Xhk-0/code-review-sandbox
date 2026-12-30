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
      background: T.surface, border: '1px solid ' + T.border, borderRadius: 12, padding: 11,
      display: 'flex', flexDirection: 'column', gap: 8, minWidth: 0, boxSizing: 'border-box',
    };
    if (clickable) base.cursor = 'pointer';
    const className = rest.className ? ('kbv-card ' + rest.className) : 'kbv-card';
    return h('section', Object.assign({}, rest, {
      className,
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
      type: 'button', title, onClick, disabled: !!disabled, className: 'kbv-btn',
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

  const NEURO_REGIONS = [
    ['cortex', '大脑皮层', 'accent'],
    ['hippocampus', '海马体', 'green'],
    ['frontal', '额叶', 'red'],
    ['amygdala', '杏仁核', 'red'],
    ['thalamus', '丘脑', 'accent'],
    ['cerebellum', '小脑', 'amber'],
    ['sensory', '感觉输入', 'green'],
    ['motor', '运动输出', 'muted'],
  ];
  const NEURO_REGION_MAP = Object.fromEntries(NEURO_REGIONS.map(([id, label, tone]) => [id, { id, label, tone }]));
  let neuroFeedbackSeq = 0;

  function StarGraph({ snap }) {
    const root = snap && snap.root;
    const [viewMode, setViewMode] = useState('basic');
    const [neuroGraph, setNeuroGraph] = useState(null);
    const [neuroStatus, setNeuroStatus] = useState({ loading: false, degraded: false, skipped: false, reason: '' });
    const [regionFilter, setRegionFilter] = useState('');
    const [neuroQuery, setNeuroQuery] = useState('');
    const [includeHistory, setIncludeHistory] = useState(false);
    const [activation, setActivation] = useState(null);
    const [activating, setActivating] = useState(false);
    const [candidates, setCandidates] = useState(null);
    const [showCandidates, setShowCandidates] = useState(false);
    const [feedbackBusy, setFeedbackBusy] = useState(false);
    const [feedbackMsg, setFeedbackMsg] = useState('');
    const [canRollback, setCanRollback] = useState(false);

    const neuroReqSeqRef = useRef(0);
    const activateReqSeqRef = useRef(0);
    const mountedRef = useRef(true);
    const regionFilterRef = useRef('');
    regionFilterRef.current = regionFilter;

    useEffect(() => {
      mountedRef.current = true;
      return () => {
        mountedRef.current = false;
        neuroReqSeqRef.current += 1;
        activateReqSeqRef.current += 1;
      };
    }, []);

    const clearActivation = React.useCallback(() => {
      activateReqSeqRef.current += 1;
      setActivation(null);
      setActivating(false);
    }, []);

    const loadNeuroGraph = React.useCallback((region) => {
      neuroReqSeqRef.current += 1;
      const reqSeq = neuroReqSeqRef.current;
      setNeuroStatus(prev => Object.assign({}, prev, { loading: true }));
      const qs = 'action=graph' + (region ? '&region=' + encodeURIComponent(region) : '');
      return neuroGet(qs)
        .then(res => {
          if (!mountedRef.current || reqSeq !== neuroReqSeqRef.current) return res;
          if (res && res.skipped && res.reason === 'kill_switch') {
            setNeuroGraph(null);
            setViewMode('basic');
            setNeuroStatus({ loading: false, degraded: false, skipped: true, reason: 'kill_switch' });
            return res;
          }
          setNeuroGraph(res || null);
          setNeuroStatus({
            loading: false,
            degraded: Boolean(res && res.degraded),
            skipped: false,
            reason: String((res && res.reason) || ''),
          });
          return res;
        })
        .catch(err => {
          if (!mountedRef.current || reqSeq !== neuroReqSeqRef.current) return null;
          setNeuroGraph(null);
          setViewMode('basic');
          setNeuroStatus({ loading: false, degraded: true, skipped: false, reason: String(err?.message || err) });
          return null;
        });
    }, []);

    const loadCandidates = React.useCallback(() => {
      return neuroGet('action=candidates')
        .then(res => {
          if (mountedRef.current && res && !res.skipped) setCandidates(res);
          return res;
        })
        .catch(() => null);
    }, []);

    useEffect(() => {
      let active = true;
      neuroReqSeqRef.current += 1;
      const reqSeq = neuroReqSeqRef.current;
      const qs = 'action=graph' + (regionFilterRef.current ? '&region=' + encodeURIComponent(regionFilterRef.current) : '');
      neuroGet(qs)
        .then(res => {
          if (!active || !mountedRef.current || reqSeq !== neuroReqSeqRef.current) return;
          if (res && res.skipped && res.reason === 'kill_switch') {
            setNeuroGraph(null);
            setViewMode('basic');
            setNeuroStatus({ loading: false, degraded: false, skipped: true, reason: 'kill_switch' });
          } else if (res && res.ok) {
            setNeuroGraph(res);
            setNeuroStatus({
              loading: false,
              degraded: Boolean(res.degraded),
              skipped: false,
              reason: String(res.reason || ''),
            });
          }
        })
        .catch(err => {
          if (!active || !mountedRef.current || reqSeq !== neuroReqSeqRef.current) return;
          setNeuroStatus({ loading: false, degraded: true, skipped: false, reason: String(err?.message || err) });
        });
      return () => { active = false; };
    }, [snap]);

    const neuroKeyOf = neuron => {
      if (!neuron) return '';
      return neuron.kind === 'page' && neuron.path ? neuron.path : (neuron.id || neuron.path || '');
    };

    const neuroMetaByPath = React.useMemo(() => {
      const map = new Map();
      ((neuroGraph && neuroGraph.neurons) || []).forEach(neuron => {
        if (!neuron) return;
        const key = neuroKeyOf(neuron);
        if (key) map.set(key, neuron);
        if (neuron.id) map.set(neuron.id, neuron);
      });
      return map;
    }, [neuroGraph]);

    const neuroSynapses = React.useMemo(() => ((neuroGraph && neuroGraph.synapses) || []), [neuroGraph]);

    const data = React.useMemo(() => {
      if (viewMode === 'neuro' && neuroGraph && neuroGraph.ok) {
        const keyById = new Map();
        const nodes = ((neuroGraph.neurons) || []).map(neuron => {
          const key = neuroKeyOf(neuron);
          if (neuron.id) keyById.set(neuron.id, key);
          return {
            path: key,
            id: neuron.id,
            kind: neuron.kind || 'page',
            filePath: neuron.path || '',
            title: neuron.title || neuron.path || neuron.id,
            name: neuron.title || neuron.id,
            type: neuron.type || (neuron.kind === 'memory' ? 'memory' : 'other'),
            region: neuron.region || '',
            context: Boolean(neuron.context),
            out: Number(neuron.out) || 0,
            in: Number(neuron.in) || 0,
          };
        });
        const nodeSet = new Set(nodes.map(node => node.path));
        const edges = neuroSynapses
          .map(syn => {
            const fromKey = keyById.get(syn.from) || syn.from_path || syn.from;
            const toKey = keyById.get(syn.to) || syn.to_path || syn.to;
            return {
              from: fromKey,
              to: toKey,
              id: syn.id,
              nt: syn.nt,
              kind: syn.kind,
              w: syn.w,
              w_eff: syn.w_eff,
            };
          })
          .filter(edge => nodeSet.has(edge.from) && nodeSet.has(edge.to));
        const linked = new Set();
        edges.forEach(edge => { linked.add(edge.from); linked.add(edge.to); });
        const isolated = nodes.filter(node => !linked.has(node.path)).length;
        return { nodes, edges, isolated, connectedCount: linked.size };
      }
      const allNodes = (snap && snap.nodes) || [];
      const rawEdges = (snap && snap.edges) || [];
      const linked = new Set();
      rawEdges.forEach(edge => { linked.add(edge.from); linked.add(edge.to); });
      const connected = allNodes
        .filter(node => linked.has(node.path))
        .slice()
        .sort((a, b) => ((Number(b.in) || 0) + (Number(b.out) || 0)) - ((Number(a.in) || 0) + (Number(a.out) || 0)));
      const nodes = connected.slice(0, 120);
      const nodeSet = new Set(nodes.map(node => node.path));
      const neuroEdgeByPair = new Map();
      neuroSynapses.forEach(syn => {
        if (syn && syn.from_path && syn.to_path) {
          neuroEdgeByPair.set(syn.from_path + '|' + syn.to_path, syn);
        }
      });
      const edges = rawEdges
        .filter(edge => nodeSet.has(edge.from) && nodeSet.has(edge.to))
        .map(edge => {
          const syn = neuroEdgeByPair.get(edge.from + '|' + edge.to);
          return syn ? Object.assign({}, edge, { id: syn.id, nt: syn.nt, kind: syn.kind, w: syn.w, w_eff: syn.w_eff }) : edge;
        });
      const isolated = allNodes.filter(node => !linked.has(node.path)).length;
      return { nodes, edges, isolated, connectedCount: connected.length };
    }, [snap, viewMode, neuroGraph, neuroSynapses]);
    const [selected, setSelected] = useState(null);
    const [query, setQuery] = useState('');
    const [localDepth, setLocalDepth] = useState(0);
    const canvasRef = useRef(null);
    const wrapRef = useRef(null);
    const apiRef = useRef(null);
    const metaRef = useRef({
      selected: null, hover: null, query: '', localDepth: 0, viewMode: 'basic', regionFilter: '',
      firedPaths: new Set(), seedPaths: new Set(), nodes: [], edges: [], adjacency: new Map(),
    });
    const posRef = useRef(new Map());
    const transformRef = useRef(null);

    const activePathSets = React.useMemo(() => {
      const firedPaths = new Set();
      const seedPaths = new Set();
      if (activation && activation.nodes) {
        (activation.initial_active || []).forEach(nid => {
          const item = activation.nodes[nid];
          const key = item ? neuroKeyOf(item) : nid;
          if (key) seedPaths.add(key);
        });
        (activation.fired || []).forEach(nid => {
          const item = activation.nodes[nid];
          const key = item ? neuroKeyOf(item) : nid;
          if (key) firedPaths.add(key);
        });
      }
      return { firedPaths, seedPaths };
    }, [activation]);

    useEffect(() => {
      metaRef.current.query = query;
      metaRef.current.localDepth = Number(localDepth) || 0;
      metaRef.current.viewMode = viewMode;
      metaRef.current.regionFilter = regionFilter;
      metaRef.current.firedPaths = activePathSets.firedPaths;
      metaRef.current.seedPaths = activePathSets.seedPaths;
      if (apiRef.current) apiRef.current.redraw();
    }, [query, localDepth, viewMode, regionFilter, activePathSets]);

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
        const neuroInfo = neuroMetaByPath.get(node.path);
        return {
          path: node.path, title: node.title || node.name || node.path, name: node.name || node.title || node.path,
          type: node.type || 'other', region: node.region || (neuroInfo ? neuroInfo.region : ''), context: Boolean(node.context),
          out: node.out, in: node.in, degree,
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

      function nodeColor(node) {
        if (meta.viewMode === 'neuro' && node && node.region && NEURO_REGION_MAP[node.region]) {
          const tone = NEURO_REGION_MAP[node.region].tone;
          return palette[tone] || palette.accent;
        }
        const type = typeof node === 'string' ? node : (node && node.type);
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
        const hasActivation = meta.viewMode === 'neuro' && (meta.firedPaths.size > 0 || meta.seedPaths.size > 0);
        const activeRegion = meta.viewMode === 'neuro' ? String(meta.regionFilter || '') : '';
        const regionAccent = region => {
          const entry = NEURO_REGION_MAP[region];
          if (entry && entry.tone === 'muted') return palette.amber || palette.accent;
          return (entry && palette[entry.tone]) || palette.accent;
        };
        const isPrimaryRegionNode = node => Boolean(activeRegion && node && node.region === activeRegion && !node.context);
        const brightness = id => {
          if (hasActivation) {
            if (meta.firedPaths.has(id) || meta.seedPaths.has(id)) return 1;
            return 0.15;
          }
          if (hasLevels) {
            if (!levels.has(id)) return 0.12;
            const level = levels.get(id);
            return level === 0 ? 1 : level === 1 ? 0.8 : level === 2 ? 0.35 : 0.12;
          }
          if (activeRegion) {
            const node = byPath.get(id);
            return isPrimaryRegionNode(node) ? 1 : 0.55;
          }
          return 1;
        };
        const edgeAlpha = edge => {
          if (hasActivation) {
            const hot = (meta.firedPaths.has(edge.from) || meta.seedPaths.has(edge.from))
              && (meta.firedPaths.has(edge.to) || meta.seedPaths.has(edge.to));
            return hot ? 0.85 : 0.08;
          }
          if (hasLevels) {
            const a = levels.get(edge.from);
            const b = levels.get(edge.to);
            if (a === 0 || b === 0) return 0.8;
            if ((a !== undefined && a <= 2) || (b !== undefined && b <= 2)) return 0.35;
            return 0.06;
          }
          if (activeRegion) {
            const a = byPath.get(edge.from);
            const b = byPath.get(edge.to);
            return (isPrimaryRegionNode(a) || isPrimaryRegionNode(b)) ? 0.8 : 0.12;
          }
          return 0.35;
        };
        edges.forEach(edge => {
          if (!visibleSet.has(edge.from) || !visibleSet.has(edge.to)) return;
          const a = byPath.get(edge.from);
          const b = byPath.get(edge.to);
          if (!a || !b) return;
          const sa = toScreen(a);
          const sb = toScreen(b);
          const ea = edgeAlpha(edge);
          const isGaba = meta.viewMode === 'neuro' && edge.nt === 'gaba';
          const regionHot = Boolean(activeRegion && !hasActivation && !hasLevels && ea >= 0.75);
          ctx.globalAlpha = ea;
          ctx.strokeStyle = isGaba
            ? (palette.red || palette.amber)
            : (regionHot ? regionAccent(activeRegion) : (ea >= 0.8 ? palette.accent : palette.border));
          ctx.lineWidth = ea >= 0.8 ? 2 : 1.3;
          if (typeof ctx.setLineDash === 'function') ctx.setLineDash(isGaba ? [5, 4] : []);
          ctx.beginPath();
          ctx.moveTo(sa.x, sa.y);
          ctx.lineTo(sb.x, sb.y);
          ctx.stroke();
          if (typeof ctx.setLineDash === 'function') ctx.setLineDash([]);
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
          ctx.fillStyle = nodeColor(node);
          ctx.fill();
          if (meta.viewMode === 'neuro' && (meta.firedPaths.has(node.path) || meta.seedPaths.has(node.path))) {
            ctx.globalAlpha = 1;
            ctx.lineWidth = 2;
            ctx.strokeStyle = meta.firedPaths.has(node.path) ? (palette.green || palette.accent) : palette.accent;
            ctx.beginPath();
            ctx.arc(s.x, s.y, Math.max(4, s.r + 3), 0, Math.PI * 2);
            ctx.stroke();
          } else if (meta.viewMode === 'neuro' && (node.region === 'amygdala' || node.region === 'thalamus')) {
            ctx.globalAlpha = b;
            ctx.lineWidth = 1.2;
            ctx.strokeStyle = node.region === 'amygdala' ? (palette.red || palette.amber) : palette.accent;
            ctx.beginPath();
            ctx.arc(s.x, s.y, Math.max(4, s.r + 2.5), 0, Math.PI * 2);
            ctx.stroke();
          }
          if (node.path === meta.selected || node.path === meta.hover) {
            ctx.globalAlpha = 1;
            ctx.lineWidth = 2;
            ctx.strokeStyle = node.path === meta.selected ? palette.accent : palette.text;
            ctx.beginPath();
            ctx.arc(s.x, s.y, Math.max(4, s.r + 2), 0, Math.PI * 2);
            ctx.stroke();
          }
          const wanted = node.path === meta.selected || hits.has(node.path) || topPaths.has(node.path)
            || (hasActivation && (meta.firedPaths.has(node.path) || meta.seedPaths.has(node.path)))
            || (hasLevels && b >= 0.35);
          if (wanted) labels.push({ node, s, force: node.path === meta.selected || hits.has(node.path) || (hasActivation && meta.firedPaths.has(node.path)) });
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
    const selectedNeuro = selected ? neuroMetaByPath.get(selected) : null;
    const selectedNeuroId = selectedNeuro ? selectedNeuro.id : '';
    const selectedExplanation = selectedNeuro && activation && activation.explanation
      ? activation.explanation[selectedNeuro.id] || null
      : null;
    const selectedSynapses = selected
      ? neuroSynapses.filter(syn => (
        (selectedNeuroId && (syn.from === selectedNeuroId || syn.to === selectedNeuroId))
        || syn.from_path === selected
        || syn.to_path === selected
      )).slice(0, 8)
      : [];
    const neighborMap = new Map();
    if (selected) {
      data.edges.forEach(edge => {
        if (edge.from === selected) neighborMap.set(edge.to, true);
        if (edge.to === selected) neighborMap.set(edge.from, true);
      });
    }
    const neighbors = Array.from(neighborMap.keys()).map(path => data.nodes.find(node => node.path === path)).filter(Boolean);
    const typeColor = type => type === 'concept' ? T.accent : type === 'source' ? T.green : T.amber;
    const regionColor = region => {
      const entry = NEURO_REGION_MAP[region];
      return entry && T[entry.tone] ? T[entry.tone] : T.accent;
    };

    const runNeuroActivate = () => {
      const q = String(neuroQuery || '').trim();
      if (!q) {
        clearActivation();
        return;
      }
      activateReqSeqRef.current += 1;
      const reqSeq = activateReqSeqRef.current;
      setActivating(true);
      const qs = 'action=activate&query=' + encodeURIComponent(q)
        + (regionFilter ? '&region=' + encodeURIComponent(regionFilter) : '')
        + (includeHistory ? '&include_history=1' : '');
      neuroGet(qs)
        .then(res => {
          if (!mountedRef.current || reqSeq !== activateReqSeqRef.current) return;
          if (res && res.skipped && res.reason === 'kill_switch') {
            setNeuroStatus({ loading: false, degraded: false, skipped: true, reason: 'kill_switch' });
            setViewMode('basic');
            setActivation(null);
            return;
          }
          setActivation(res || null);
        })
        .catch(err => {
          if (!mountedRef.current || reqSeq !== activateReqSeqRef.current) return;
          setNeuroStatus(prev => Object.assign({}, prev, { degraded: true, reason: String(err?.message || err) }));
          setActivation(null);
        })
        .finally(() => {
          if (mountedRef.current && reqSeq === activateReqSeqRef.current) setActivating(false);
        });
    };

    const submitFeedback = (edgeId, fbAction) => {
      if (!edgeId || feedbackBusy) return;
      neuroFeedbackSeq += 1;
      setFeedbackBusy(true);
      setFeedbackMsg('');
      neuroPost({
        action: 'feedback',
        event_id: 'ui-' + Date.now() + '-' + neuroFeedbackSeq,
        feedback_action: fbAction,
        targets: [edgeId],
        reward: 0.8,
        actor: 'user',
        detail: 'view-graph-explicit',
      })
        .then(res => {
          if (res && res.skipped) {
            setFeedbackMsg('神经层已关闭（kill switch），未写入');
            return;
          }
          setCanRollback(true);
          setFeedbackMsg((fbAction === 'reinforce' ? '已记录强化反馈' : '已记录抑制反馈') + '（仅写入 dataDir/neuro，rev ' + (res && res.revision) + '）');
          loadNeuroGraph(regionFilter);
        })
        .catch(err => setFeedbackMsg('反馈失败：' + String(err?.message || err)))
        .finally(() => setFeedbackBusy(false));
    };

    const runRollback = () => {
      if (feedbackBusy) return;
      setFeedbackBusy(true);
      setFeedbackMsg('');
      neuroPost({ action: 'rollback' })
        .then(res => {
          setCanRollback(false);
          setFeedbackMsg(res && res.ok ? '已撤销上一步神经权重变更' : ('无法撤销：' + String((res && res.reason) || '无备份')));
          loadNeuroGraph(regionFilter);
        })
        .catch(err => setFeedbackMsg('撤销失败：' + String(err?.message || err)))
        .finally(() => setFeedbackBusy(false));
    };

    const selectRegion = nextRegion => {
      const normalized = nextRegion || '';
      regionFilterRef.current = normalized;
      transformRef.current = null;
      clearActivation();
      setRegionFilter(normalized);
      setSelected(null);
      loadNeuroGraph(normalized);
    };

    if (!data.nodes.length) {
      return h(Card, null,
        h(CardHeader, { eyebrow: '关系图', title: '知识库星图', subtitle: '当前快照没有可绘制的关系边（' + ((snap && snap.nodes) || []).length + ' 个节点未连接）' }),
        regionFilter ? h(ActionRow, null, h(ActionButton, { label: '清除脑区筛选', small: true, onClick: () => selectRegion('') })) : null,
        h('div', { style: { fontSize: 12, opacity: 0.65, padding: '18px 0', textAlign: 'center' } }, '暂无可绘制节点'));
    }

    const regionCounts = (neuroGraph && neuroGraph.regions) || {};
    const neuroReady = Boolean(neuroGraph && neuroGraph.ok && !neuroStatus.skipped);

    return h('div', { style: { display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'flex-start', minWidth: 0 } },
      h(Card, { style: { flex: '2 1 560px', minWidth: 0 } },
        h('div', { style: { display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'flex-start' } },
          h('div', { style: { minWidth: 0, flex: '1 1 220px' } },
            h('div', { style: { fontSize: 10.5, letterSpacing: 0.8, opacity: 0.55, marginBottom: 3 } },
              viewMode === 'neuro' ? '关系图 · 类脑分区（只读激活）' : '关系图 · FORCE GRAPH'),
            h('div', { style: { display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' } },
              h('div', { style: { fontWeight: 650, fontSize: 14 } }, '知识库星图'),
              neuroStatus.skipped ? h(Chip, { color: T.muted }, '神经层已关闭') : null,
              neuroStatus.degraded ? h(Chip, { color: T.amber }, '神经层降级 · 基础回退') : null),
            h('div', { style: { fontSize: 11, opacity: 0.65, marginTop: 3, lineHeight: 1.5 } },
              '节点 ' + data.nodes.length + (data.connectedCount > data.nodes.length ? ' / ' + data.connectedCount + ' 已连接' : '') + ' · 边 ' + data.edges.length
              + (data.isolated ? ' · 孤立节点 ' + data.isolated + ' 个未绘制' : '') + ' · 拖动节点 / 滚轮缩放 / 双击空白适应')),
          h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' } },
            h(ActionButton, {
              label: '基础星图', small: true, tone: viewMode === 'basic' ? 'accent' : undefined,
              onClick: () => { transformRef.current = null; clearActivation(); setViewMode('basic'); setRegionFilter(''); },
            }),
            h(ActionButton, {
              label: '类脑分区', small: true, tone: viewMode === 'neuro' ? 'accent' : undefined,
              disabled: neuroStatus.skipped,
              title: neuroStatus.skipped ? '已由 neuroEnabled 关闭' : '按 8 脑区着色并启用只读稀疏激活',
              onClick: () => {
                transformRef.current = null;
                setViewMode('neuro');
                loadNeuroGraph(regionFilter);
                if (!candidates) loadCandidates();
              },
            }),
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
        viewMode === 'neuro' ? h('div', { style: { display: 'flex', flexDirection: 'column', gap: 8, padding: '8px 10px', borderRadius: 10, background: T.surface2, border: '1px solid ' + T.border } },
          h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' } },
            h(ActionButton, {
              label: '全部脑区', small: true, tone: !regionFilter ? 'accent' : undefined,
              onClick: () => selectRegion(''),
            }),
            NEURO_REGIONS.map(([rid, rlabel]) => h(ActionButton, {
              key: rid, small: true, tone: regionFilter === rid ? 'accent' : undefined,
              label: rlabel + ' (' + (regionCounts[rid] || 0) + ')',
              onClick: () => selectRegion(regionFilter === rid ? '' : rid),
            }))),
          h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' } },
            h('input', {
              value: neuroQuery, onChange: event => setNeuroQuery(event.target.value),
              onKeyDown: event => { if (event.key === 'Enter') runNeuroActivate(); },
              placeholder: '只读稀疏激活查询（不写盘）', 'aria-label': '神经激活查询',
              style: { flex: '1 1 200px', minWidth: 160, padding: '5px 8px', borderRadius: 8, border: '1px solid ' + T.border, background: T.surface, color: 'inherit', font: 'inherit', fontSize: 12 },
            }),
            h('label', { style: { display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11, opacity: 0.78, cursor: 'pointer' } },
              h('input', { type: 'checkbox', checked: includeHistory, onChange: event => setIncludeHistory(event.target.checked) }),
              '含历史'),
            h(ActionButton, { label: activating ? '激活中…' : '神经激活', small: true, tone: 'accent', disabled: activating, onClick: runNeuroActivate }),
            activation ? h(ActionButton, { label: '清除激活', small: true, onClick: clearActivation }) : null,
            h(ActionButton, {
              label: showCandidates ? '收起提案' : '候选提案', small: true,
              onClick: () => {
                const next = !showCandidates;
                setShowCandidates(next);
                if (next && !candidates) loadCandidates();
              },
            })),
          activation ? h('div', { style: { fontSize: 11, opacity: 0.78, display: 'flex', gap: 10, flexWrap: 'wrap' } },
            h('span', null, '种子 ' + (activation.initial_active || []).length),
            h('span', null, '越阈激活 ' + (activation.fired || []).length),
            h('span', null, '扩展边 ' + (activation.expanded_edges || 0)),
            h('span', null, '跳数 ' + (activation.num_hops || 0)),
            h('span', null, '耗时 ' + (activation.elapsed_ms || 0) + 'ms'),
            (activation.conflict_candidates || []).length ? h('span', { style: { color: T.red } }, '冲突候选 ' + activation.conflict_candidates.length) : null,
            h('span', { style: { opacity: 0.7 } }, '· 只读检索不改写权重')) : null) : null,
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
          (viewMode === 'neuro'
            ? [['大脑皮层/丘脑', T.accent], ['海马体/感觉', T.green], ['额叶/杏仁核/GABA虚线', T.red], ['小脑', T.amber], ['运动', T.muted]]
            : [['概念', T.accent], ['来源', T.green], ['其他', T.amber]]
          ).map(([label, color]) => h('span', { key: label, style: { display: 'inline-flex', alignItems: 'center', gap: 5 } },
            h('span', { style: { display: 'inline-block', width: 8, height: 8, borderRadius: 99, background: color } }), label)),
          h('span', { style: { opacity: 0.75 } }, '点击节点查看详情 · 拖动节点重排 · 拖动空白平移 · 滚轮缩放 · 双击空白适应')),
        viewMode === 'neuro' && showCandidates ? h('div', { style: { border: '1px solid ' + T.border, borderRadius: 10, padding: 10, background: T.surface2, display: 'grid', gap: 6, fontSize: 11 } },
          h('div', { style: { fontWeight: 600 } }, '只读候选提案（仅建议，不自动写知识库或删除文件）'),
          candidates ? h('div', { style: { display: 'flex', gap: 12, flexWrap: 'wrap', opacity: 0.85 } },
            h('span', null, '海马体巩固提案：' + ((candidates.consolidation || []).length)),
            h('span', null, '小胶质候选：' + ((candidates.microglia || []).length))) : h('span', { style: { opacity: 0.65 } }, '读取候选中…'),
          candidates && (candidates.consolidation || []).slice(0, 5).map(item => h('div', { key: item.id, style: { opacity: 0.85 } },
            '巩固候选 · ' + item.id + ' · score ' + item.score + '（支持会话 ' + item.support_sessions + '）')),
          candidates && (candidates.microglia || []).slice(0, 6).map((item, idx) => h('div', { key: String(item.action) + '-' + idx, style: { opacity: 0.8 } },
            item.action + ' · ' + (item.target || (item.targets || []).join(', '))))) : null),
      selectedNode ? h(Card, { style: { flex: '1 1 260px', minWidth: 240 } },
        h(CardHeader, {
          eyebrow: '选中节点', title: selectedNode.title || selectedNode.name || selectedNode.path, subtitle: selectedNode.path,
          badge: h('div', { style: { display: 'flex', gap: 4, flexWrap: 'wrap' } },
            h(Chip, { color: typeColor(selectedNode.type) }, selectedNode.type || 'other'),
            selectedNeuro && NEURO_REGION_MAP[selectedNeuro.region]
              ? h(Chip, { color: regionColor(selectedNeuro.region) }, NEURO_REGION_MAP[selectedNeuro.region].label)
              : null),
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
        selectedNeuro ? h('div', { style: { display: 'flex', gap: 10, flexWrap: 'wrap', fontSize: 11, opacity: 0.78 } },
          h('span', null, '阈值 θ ' + selectedNeuro.threshold),
          h('span', null, '显著性 S ' + selectedNeuro.salience),
          h('span', null, '状态 ' + selectedNeuro.state)) : null,
        selectedExplanation ? h('div', { style: { padding: 8, borderRadius: 8, background: T.surface2, border: '1px solid ' + T.border, fontSize: 11, display: 'grid', gap: 4 } },
          h('div', { style: { fontWeight: 600 } }, '本次激活解释（只读）'),
          h('div', null, '电流 I=' + Number(selectedExplanation.current || 0).toFixed(3) + ' · 概率 p=' + Number(selectedExplanation.probability || 0).toFixed(3) + ' · 首跳 ' + selectedExplanation.first_step),
          (selectedExplanation.inputs || []).slice(0, 4).map(inp => h('div', { key: inp.edge, style: { opacity: 0.8 } },
            inp.nt + ' · w_eff=' + Number(inp.w_eff || 0).toFixed(2) + ' · 贡献 ' + Number(inp.contribution || 0).toFixed(2)))) : null,
        selectedNode.filePath || selectedNode.kind !== 'memory'
          ? h(NoteLink, { root, path: selectedNode.filePath || selectedNode.path })
          : null,
        viewMode === 'neuro' && selectedSynapses.length ? h('div', { style: { display: 'grid', gap: 6 } },
          h('div', { style: { fontSize: 11, opacity: 0.65 } }, '显式突触反馈（仅点击写入 dataDir/neuro）'),
          selectedSynapses.slice(0, 4).map(syn => h('div', { key: syn.id, style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, flexWrap: 'wrap', fontSize: 11, padding: '4px 6px', borderRadius: 6, background: T.surface2 } },
            h('span', { style: { overflowWrap: 'anywhere' } }, syn.kind + ' (' + syn.nt + ', w=' + Number(syn.w || 0).toFixed(2) + ')'),
            h('div', { style: { display: 'flex', gap: 4 } },
              h(ActionButton, { label: '有用·强化', small: true, disabled: feedbackBusy, onClick: () => submitFeedback(syn.id, 'reinforce') }),
              h(ActionButton, { label: '无关·抑制', small: true, disabled: feedbackBusy, onClick: () => submitFeedback(syn.id, 'inhibit') })))),
          canRollback ? h(ActionButton, { label: '撤销上次反馈', small: true, disabled: feedbackBusy, onClick: runRollback }) : null,
          feedbackMsg ? h('div', { style: { fontSize: 11, opacity: 0.78 } }, feedbackMsg) : null) : null,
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

  const KBV_STYLE_ID = 'dsh-kb-viz-devour-styles';
  const KBV_CSS = [
    '.kbv-card{transition:border-color 140ms ease,background 140ms ease,opacity 140ms ease;}',
    '.kbv-card:hover{border-color:var(--dsw-alias-border-l2);}',
    '.kbv-btn{transition:filter 140ms ease,background 140ms ease,opacity 140ms ease;}',
    '.kbv-btn:not(:disabled):hover{filter:brightness(1.08);}',
    '.kbv-btn:focus-visible{outline:2px solid var(--dsw-alias-brand-primary);outline-offset:2px;}',
    '.kbv-link{text-decoration:none;}',
    '.kbv-link:hover{text-decoration:underline;}',
    '.kbv-field:focus-visible{outline:2px solid var(--dsw-alias-brand-primary);outline-offset:1px;}',
    '.kbv-row{transition:border-color 140ms ease,background 140ms ease;}',
    '.kbv-row:hover{border-color:var(--dsw-alias-border-l2);}',
  ].join('');
  function ensureKbvStyles() {
    if (typeof document === 'undefined' || !document.head) return null;
    if (document.getElementById(KBV_STYLE_ID)) return null;
    const element = document.createElement('style');
    element.id = KBV_STYLE_ID;
    element.textContent = KBV_CSS;
    document.head.appendChild(element);
    return element;
  }

  function copyTextToClipboard(text) {
    if (typeof navigator !== 'undefined' && navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(() => true).catch(() => false);
    }
    return Promise.resolve(false);
  }

  function CopyTextButton({ text, label, title, tone }) {
    const [state, setState] = useState('');
    const onCopy = () => {
      copyTextToClipboard(String(text || '')).then(ok => {
        setState(ok ? '已复制' : '复制失败，请手动选择');
        setTimeout(() => setState(''), 1800);
      });
    };
    return h(ActionButton, {
      label: state || label || '复制命令', small: true, tone, onClick: onCopy,
      title: title || '复制到剪贴板',
    });
  }

  const DEVOUR_API = '/plugins/dsh-kb-viz/devour';

  function devourFetch(url, options) {
    const requestOptions = Object.assign({}, options || {});
    const timeoutMs = Math.max(10000, Number(requestOptions.timeoutMs) || 60000);
    delete requestOptions.timeoutMs;
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
    return fetch(url, Object.assign({ cache: 'no-store' }, requestOptions, ctrl ? { signal: ctrl.signal } : {}))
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

  const EVOLUTION_API = '/plugins/dsh-kb-viz/evolution';
  function evolutionGet(action) { return devourFetch(EVOLUTION_API + '?action=' + encodeURIComponent(action || 'status')); }
  function evolutionPost(payload) {
    return devourFetch(EVOLUTION_API, {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload), timeoutMs: 150000,
    });
  }

  const NEURO_API = '/plugins/dsh-kb-viz/neuro';
  function neuroGet(qs) { return devourFetch(NEURO_API + '?' + qs, { timeoutMs: 25000 }); }
  function neuroPost(payload) {
    return devourFetch(NEURO_API, {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload), timeoutMs: 25000,
    });
  }

  function safeExternalUrl(value) {
    try {
      const parsed = new URL(String(value || ''));
      return parsed.protocol === 'https:' ? parsed.href : '';
    } catch {
      return '';
    }
  }

  function PartProposalList({ proposals }) {
    if (!proposals || !proposals.length) return null;
    return h(Card, null,
      h(CardHeader, {
        eyebrow: '复用提案', title: '来源插件提取的零件',
        subtitle: '提案只保存定义与出处，不会自动安装或启用；实现前仍须走公开审核仓库。',
        badge: h(Chip, { color: T.amber }, proposals.length + ' 个 proposed'),
      }),
      h('div', { style: { display: 'grid', gap: 8, maxHeight: 320, overflow: 'auto' } },
        proposals.map(proposal => {
          const source = (proposal.provenance && proposal.provenance.source) || {};
          const href = safeExternalUrl(source.url);
          return h('div', {
            key: proposal.id,
            style: { padding: '9px 10px', border: '1px solid ' + T.border, borderRadius: 9, background: T.surface2 },
          },
            h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' } },
              h('b', { style: { fontSize: 12 } }, proposal.name || proposal.id),
              h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap' } },
                proposal.kind ? h(Chip, null, proposal.kind) : null,
                h(Chip, { color: T.amber }, (proposal.status || 'proposed') + ' · 未启用'))),
            h('div', { style: { fontSize: 11, opacity: 0.72, marginTop: 4, lineHeight: 1.6 } },
              (proposal.provenance && proposal.provenance.file ? proposal.provenance.file : proposal.id)
              + (source.name ? ' · 来源 ' + source.name : '')),
            href ? h('a', {
              href, target: '_blank', rel: 'noopener noreferrer',
              style: { display: 'inline-block', marginTop: 4, fontSize: 11, color: T.accent, textDecoration: 'none' },
            }, '打开来源 ↗') : null);
        })));
  }

  const DEFAULT_PROVIDERS = [
    { id: 'github', name: 'GitHub', enabled: true },
    { id: 'gitcode', name: 'GitCode', enabled: true },
    { id: 'dshmarket', name: 'DSH Market 目录', enabled: true },
    { id: 'npm', name: 'npm registry', enabled: true },
    { id: 'openvsx', name: 'Open VSX', enabled: true },
    { id: 'ranked', name: '聚合排序', enabled: true },
    { id: 'local', name: '本机已装插件', enabled: true },
  ];
  const FETCH_LABELS = { local: '本机目录', github: 'GitHub 只读抓取', gitcode: 'GitCode v5 只读抓取', npm: 'npm 包只读读取' };
  const CACHE_LABELS = { hit: '缓存命中', miss: '实时索引', stale: '索引不可达，已回退旧缓存' };

  function CapsuleNotice({ capsule, title }) {
    if (!capsule) return null;
    const manifest = capsule.manifest || {};
    const entries = manifest.entries || [];
    const recommendations = manifest.recommendations || [];
    const parts = manifest.parts || [];
    const source = manifest.source || {};
    const sourceHref = safeExternalUrl(source.url);
    const planCommand = 'python src/kb_viz_ingest.py plan "' + capsule.capsule_dir
      + '" --kb-root <知识库根目录>';
    const risks = manifest.risks || [];
    const kindLabel = (manifest.capsule_type || capsule.capsule_type) === 'evolution'
      ? '模型进化'
      : ((manifest.capsule_type || capsule.capsule_type) === 'market-scan' ? '市场扫描' : '拆解');
    return h(AlertCard, { tone: 'ok', title: title || '知识摄入胶囊已生成' },
      h('div', { style: { fontSize: 11, opacity: 0.72, marginBottom: 3 } },
        kindLabel + '胶囊 · ' + (manifest.capsule_id || capsule.capsule_id || '')
        + (capsule.deduplicated ? ' · 复用已有' : ' · 新写入')),
      h('div', { style: { overflowWrap: 'anywhere', fontFamily: 'monospace', fontSize: 11 } }, capsule.capsule_dir),
      h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 } },
        h(Chip, { color: T.green }, 'SHA-256 已校验'),
        parts.length ? h(Chip, null, '零件 ' + parts.length) : null,
        entries.length ? h(Chip, null, '候选 ' + entries.length) : null,
        recommendations.length ? h(Chip, null, '推荐 ' + recommendations.length) : null,
        risks.slice(0, 4).map(risk => h(Chip, { key: risk, color: T.amber }, '风险 · ' + risk))),
      h('div', { style: { fontSize: 11, marginTop: 6, opacity: 0.8, lineHeight: 1.6 } },
        (capsule.deduplicated ? '检测到完全相同材料，已复用。' : '已写入 capsule.md、manifest.json 与 SHA-256。')
        + ' WorkBuddy 核对后才可通过独立 CLI 显式入库；插件没有写入知识库。'),
      sourceHref ? h('a', {
        href: sourceHref, target: '_blank', rel: 'noopener noreferrer', className: 'kbv-link',
        style: { display: 'inline-block', marginTop: 5, fontSize: 11, color: T.accent },
      }, '查看来源 ↗') : null,
      h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginTop: 6 } },
        h('span', { style: { fontSize: 10.5, opacity: 0.68, overflowWrap: 'anywhere', flex: '1 1 220px' } },
          'WorkBuddy 先执行 dry-run：' + planCommand),
        h(CopyTextButton, { text: planCommand, label: '复制 plan 命令' })));
  }

  const PARTS_API = '/plugins/dsh-kb-viz/parts';
  function partsGet(qs) { return devourFetch(PARTS_API + '?' + qs); }
  function partsPost(payload) {
    return devourFetch(PARTS_API, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload) });
  }

  function PartsTab({ onChanged, refreshTick }) {
    const [data, setData] = useState(null);
    const [proposals, setProposals] = useState(null);
    const [category, setCategory] = useState('');
    const [query, setQuery] = useState('');
    const [busy, setBusy] = useState('');
    const [error, setError] = useState('');
    const [notice, setNotice] = useState('');
    const [cascade, setCascade] = useState(null);
    const [statusFilter, setStatusFilter] = useState('all');
    const alive = useRef(true);

    const load = (cat, q) => Promise.all([
      partsGet('action=list&category=' + encodeURIComponent(cat || '') + '&query=' + encodeURIComponent(q || '')),
      partsGet('action=proposals'),
    ]).then(([j, p]) => {
      if (alive.current) {
        setData(j);
        setProposals((p && p.proposals) || []);
      }
      return j;
    });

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

    return h('div', { style: { display: 'grid', gap: 8 } },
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
            onKeyDown: event => { if (event.key === 'Enter') applyFilter(category, query); },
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
      h(PartProposalList, { proposals }),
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
          ? h('div', { style: { display: 'grid', gap: 8 } }, parts.map(part => h(Card, { key: part.id, style: { opacity: part.installed ? 1 : 0.92 } },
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
    const [capsule, setCapsule] = useState(null);
    const [marketCapsule, setMarketCapsule] = useState(null);
    const [capsules, setCapsules] = useState([]);
    const [providers, setProviders] = useState(DEFAULT_PROVIDERS);
    const [searchMeta, setSearchMeta] = useState(null);
    const [handoff, setHandoff] = useState(null);
    const [proposalResult, setProposalResult] = useState(null);
    const [evolution, setEvolution] = useState(null);
    const [evolutionRun, setEvolutionRun] = useState(null);
    const [evolutionCapsule, setEvolutionCapsule] = useState(null);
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

    const loadCapsules = () => devourGet('action=capsules&limit=20').then(j => {
      if (alive.current) setCapsules(j.capsules || []);
    });

    useEffect(() => {
      alive.current = true;
      loadLedger().catch(e => { if (alive.current) setError(String(e?.message || e)); });
      evolutionGet('status').then(j => { if (alive.current) setEvolution(j); }).catch(() => {});
      devourGet('action=providers').then(j => {
        if (alive.current && j && Array.isArray(j.providers) && j.providers.length) setProviders(j.providers);
      }).catch(() => {});
      loadCapsules().catch(() => {});
      return () => { alive.current = false; };
    }, []);

    const run = (label, task) => {
      setBusy(label); setError('');
      return task()
        .catch(e => { if (alive.current) setError(String(e?.message || e)); })
        .finally(() => { if (alive.current) setBusy(''); });
    };

    const runSearch = nextProvider => {
      const target = nextProvider || provider;
      if (!query.trim() && target !== 'local' && target !== 'dshmarket') { setError('请输入关键词或功能描述'); return; }
      if (nextProvider && nextProvider !== provider) setProvider(nextProvider);
      run('search', () => {
        setDissection(null); setPlan(null); setDraft(''); setCopied('');
        setMarketCapsule(null); setEvolutionCapsule(null); setSearchMeta(null);
        return devourGet('action=search&provider=' + encodeURIComponent(target) + '&query=' + encodeURIComponent(query.trim()) + '&limit=10')
          .then(j => {
            if (alive.current) {
              setResults(j.results || []);
              setSearchMeta(j.meta || null);
              if (Array.isArray(j.providers) && j.providers.length) setProviders(j.providers);
              setStage('search');
            }
            return loadLedger();
          });
      });
    };
    const doSearch = () => runSearch(provider);

    const doDissect = item => {
      run('dissect', () => {
        setPlan(null); setDraft(''); setCopied('');
        const payload = item.source === 'local'
          ? { action: 'dissect', target: item.path }
          : { action: 'dissect', repo: item.repo || item.full_name, provider: item.fetch_provider || 'github' };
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

    const selectedIds = () => Object.keys(selected).filter(id => selected[id]);
    const doCapsule = () => {
      if (!dissection) return;
      run('capsule', () => {
        setCapsule(null);
        return devourPost({
          action: 'capsule', target: dissection.target, parts: selectedIds(),
        }).then(j => {
          if (alive.current) setCapsule(j);
          return Promise.all([loadLedger(), loadCapsules()]);
        });
      });
    };

    const doMarketCapsule = () => {
      if (!query.trim()) { setError('请输入关键词或功能描述'); return; }
      run('market-capsule', () => {
        setMarketCapsule(null);
        return devourPost({
          action: 'market-capsule', provider, query: query.trim(), limit: 10,
        }).then(j => {
          if (alive.current) setMarketCapsule(j);
          return Promise.all([loadLedger(), loadCapsules()]);
        });
      });
    };

    const doPropose = () => {
      if (!dissection) return;
      run('propose', () => {
        setProposalResult(null);
        return devourPost({
          action: 'propose-parts', target: dissection.target, parts: selectedIds(),
        }).then(j => {
          if (alive.current) setProposalResult(j);
          return loadLedger();
        });
      });
    };

    const doEvolution = () => run('evolution', () => evolutionPost({ action: 'run' }).then(j => {
      if (alive.current) {
        setEvolutionRun(j);
        setEvolutionCapsule(null);
        setEvolution(previous => Object.assign({}, previous || {}, {
          llmReady: true,
          provider: (j.model || {}).provider || (previous && previous.provider) || '',
          model: (j.model || {}).model || (previous && previous.model) || '',
          lastRun: j,
        }));
      }
      return Promise.all([loadLedger(), loadCapsules()]);
    }));

    const doEvolutionCapsule = () => run('evolution-capsule', () => {
      setEvolutionCapsule(null);
      return devourPost({ action: 'evolution-capsule' }).then(j => {
        if (alive.current) setEvolutionCapsule(j);
        return Promise.all([loadLedger(), loadCapsules()]);
      });
    });

    const doHandoff = () => run('handoff', () => devourGet('action=handoff').then(j => {
      if (alive.current) setHandoff(j);
      return loadLedger();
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
      search: '搜索中…', dissect: '拆解中…', plan: '生成计划…', capsule: '生成吸收胶囊…',
      propose: '记录零件提案…', evolution: '模型归纳中…', record: '记录中…', draft: '生成草案…', ledger: '刷新账本…',
      'market-capsule': '生成市场胶囊…', 'evolution-capsule': '生成进化胶囊…', capsules: '刷新胶囊…',
      handoff: '生成交接包…',
    }[busy] || busy) : '空闲';
    const statusColor = error ? T.red : busy ? T.amber : T.green;
    const selectedCount = Object.keys(selected).filter(id => selected[id]).length;
    const kinds = (summary && summary.by_kind) || {};
    const metaErrors = (searchMeta && Array.isArray(searchMeta.errors)) ? searchMeta.errors : [];
    const metaCache = (searchMeta && searchMeta.cache) || ((searchMeta && searchMeta.provider_meta && searchMeta.provider_meta.dshmarket) || {}).cache || '';
    const metaErrorNames = new Set(metaErrors.map(row => row.provider));
    const metaProviders = (searchMeta && Array.isArray(searchMeta.providers)) ? searchMeta.providers : [];
    const metaWorkerCount = searchMeta && typeof searchMeta.max_workers === 'number' ? searchMeta.max_workers : 0;
    const currentProviderName = (providers.find(row => row.id === provider) || {}).name || provider;

    const stageItems = [
      { id: 'search', label: '搜索候选', count: results.length, hint: '多市场 · 可聚合' },
      { id: 'dissect', label: '拆解', count: dissection ? (((dissection.stats || {}).parts) || 0) : 0, hint: dissection ? dissection.name : '未选择' },
      { id: 'plan', label: '复刻计划', count: plan && plan.plan ? ((plan.plan.steps || []).length) : 0, hint: plan ? '仅 staging' : '未生成' },
      { id: 'ledger', label: '进化账本', count: summary ? summary.total : events.length, hint: '记录 · 胶囊 · 经验' },
      { id: 'draft', label: '知识库草案', count: draft ? 1 : 0, hint: draft ? '可复制' : '未生成' },
    ];

    const renderSearch = () => h('div', { style: { display: 'grid', gap: 12, minWidth: 0 } },
      h(Card, null,
        h(CardHeader, {
          eyebrow: '1 · 搜索', title: '搜索候选插件', subtitle: 'GitHub / GitCode / DSH Market / npm / Open VSX / 聚合排序 / 本机；只读公开元数据并保留可点击出处。',
          badge: results.length ? h(Chip, { color: T.accent }, results.length + ' 个候选') : null,
        }),
        h('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' } },
          h('select', {
            value: provider, 'aria-label': '搜索来源', className: 'kbv-field', onChange: event => setProvider(event.target.value),
            style: { padding: '5px 8px', borderRadius: 8, border: '1px solid ' + T.border, background: T.surface2, color: 'inherit', font: 'inherit', fontSize: 12 },
          },
            providers.map(row => h('option', {
              key: row.id, value: row.id, disabled: row.enabled === false,
            }, row.name + (row.enabled === false ? '（已停用）' : '')))),
          h('input', {
            value: query, onChange: event => setQuery(event.target.value), placeholder: '关键词或功能描述，如 "知识库 搜索"', 'aria-label': '搜索关键词',
            className: 'kbv-field',
            onKeyDown: event => { if (event.key === 'Enter' && !busy) doSearch(); },
            style: { flex: 1, minWidth: 180, padding: '5px 8px', borderRadius: 8, border: '1px solid ' + T.border, background: T.surface2, color: 'inherit', font: 'inherit', fontSize: 12 },
          }),
          h(ActionButton, { label: busy === 'search' ? '搜索中…' : '搜索', onClick: doSearch, disabled: !!busy, tone: 'accent' }),
          h(ActionButton, {
            label: busy === 'market-capsule' ? '生成中…' : '生成市场扫描胶囊', onClick: doMarketCapsule, disabled: !!busy,
            title: '把本次检索的公开元数据生成带出处与校验和的待审核胶囊，供 WorkBuddy 入库',
          })),
        h('div', { style: { fontSize: 11, opacity: 0.58, lineHeight: 1.6 } }, '搜索后可在新窗口打开来源；本机包、GitHub 仓库、npm 包以及已启用 fetch 的 GitCode 仓库可继续只读拆解。'),
        metaProviders.length ? h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' } },
          metaProviders.map(name => h(Chip, { key: name, color: metaErrorNames.has(name) ? T.red : T.green },
            name + (metaErrorNames.has(name) ? ' · 失败' : ' · 已返回'))),
          typeof (searchMeta || {}).merged === 'number' ? h(Chip, { color: T.accent }, '合并去重 ' + searchMeta.merged) : null,
          metaWorkerCount > 1 ? h(Chip, null, '并发 ' + metaWorkerCount) : null) : null,
        metaCache ? h('div', { style: { fontSize: 11, opacity: 0.62 } }, 'DSH Market 索引：' + (CACHE_LABELS[metaCache] || metaCache)) : null,
        metaErrors.length ? h(AlertCard, { tone: 'warn', title: '部分市场未能返回结果' },
          h('div', { style: { display: 'grid', gap: 5 } }, metaErrors.map(row => h('div', {
            key: row.provider, style: { display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' },
          },
            h('span', { style: { overflowWrap: 'anywhere', flex: '1 1 200px' } }, row.provider + '：' + (row.error || '未知错误')),
            h(ActionButton, {
              label: '重试 ' + row.provider, small: true, disabled: !!busy || !query.trim(),
              onClick: () => runSearch(row.provider),
            }))))) : null,
        h(CapsuleNotice, { capsule: marketCapsule, title: '市场扫描胶囊已生成' })),
      busy === 'search' && !results.length
        ? h(Card, null,
          h('div', { style: { display: 'flex', alignItems: 'center', gap: 8, fontSize: 12 } },
            h('span', { style: { display: 'inline-block', width: 8, height: 8, borderRadius: 99, background: T.amber } }),
            h('span', null, '正在检索市场候选（' + currentProviderName + '）…')),
          h('div', { style: { fontSize: 11, opacity: 0.6 } }, '聚合排序会并发查询已启用的远程市场，并隔离单个市场的失败。'))
        : null,
      results.length
        ? h('div', { style: { display: 'grid', gap: 10 } }, results.map((item, index) => {
          const href = safeExternalUrl(item.html_url);
          const homepageHref = safeExternalUrl(item.homepage);
          const canDissect = item.source === 'local' || item.fetchable === true || item.source === 'github';
          const providerLabel = { local: '本机插件', github: 'GitHub', gitcode: 'GitCode', dshmarket: 'DSH Market', npm: 'npm', openvsx: 'Open VSX' }[item.source || item.provider] || item.source || '市场';
          const fetchLabel = FETCH_LABELS[item.fetch_provider] || '';
          return h(Card, { key: (item.full_name || item.path || 'item') + index },
          h(CardHeader, {
            eyebrow: providerLabel + (item.version ? ' · v' + item.version : '') + (item.category ? ' · ' + item.category : ''),
            title: item.full_name || item.path || item.title || '(unknown)',
            subtitle: item.title && item.title !== item.full_name ? item.title : '',
            badge: h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap' } },
              h(Chip, null, '★ ' + (item.stars || 0)),
              item.downloads ? h(Chip, null, '下载 ' + item.downloads) : null,
              h(Chip, null, '许可证 ' + (item.license || '未知'))),
          }),
          h('div', { style: { fontSize: 12, opacity: 0.82, lineHeight: 1.65 } }, item.description || '(无描述)'),
          item.keywords ? h('div', { style: { fontSize: 11, opacity: 0.6, overflowWrap: 'anywhere' } }, '关键词：' + item.keywords) : null,
          ((item.risks && item.risks.length) || (item.also_in && item.also_in.length)) ? h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap' } },
            (item.risks || []).map(risk => h(Chip, { key: risk, color: T.amber }, '风险 · ' + risk)),
            (item.also_in || []).map(other => h(Chip, { key: 'also-' + other, color: T.accent }, '同见于 ' + other))) : null,
          h(ActionRow, null,
            href ? h('a', {
              href, target: '_blank', rel: 'noopener noreferrer', className: 'kbv-link',
              style: { alignSelf: 'flex-start', fontSize: 12, color: T.accent },
            }, '打开来源仓库或页面 ↗') : h('span', { style: { fontSize: 11, color: T.amber } }, '该市场结果未提供安全 HTTPS 链接'),
            homepageHref && homepageHref !== href ? h('a', {
              href: homepageHref, target: '_blank', rel: 'noopener noreferrer', className: 'kbv-link',
              style: { alignSelf: 'flex-start', fontSize: 12, color: T.accent },
            }, '打开主页 ↗') : null),
          h(ActionRow, { style: { justifyContent: 'space-between' } },
            h('div', { style: { fontSize: 11, opacity: 0.55 } },
              '候选 #' + String(index + 1)
              + (typeof item.score === 'number' ? ' · 排序分 ' + item.score : '')
              + (canDissect && fetchLabel ? ' · ' + fetchLabel : '')),
            canDissect
              ? h(ActionButton, { label: busy === 'dissect' ? '拆解中…' : '拆解', onClick: () => doDissect(item), disabled: !!busy, tone: 'accent' })
              : h(Chip, null, '仅索引 · 不可安全抓取')));
        }))
        : (busy === 'search' ? null : h(EmptyCard, {
          title: '尚无候选', hint: '输入功能描述并搜索；也可以切换到本机已装插件。',
          action: h(ActionButton, { label: '重试搜索', onClick: doSearch, disabled: !!busy || !query.trim(), tone: 'accent' }),
        })));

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
            h(ActionRow, { style: { flexWrap: 'wrap', justifyContent: 'flex-end' } },
              h(ActionButton, {
                label: busy === 'plan' ? '生成中…' : '复刻计划', onClick: doPlan,
                disabled: !partsList.length || !selectedCount || !!busy, tone: 'accent',
              }),
              h(ActionButton, {
                label: busy === 'capsule' ? '生成中…' : '吸收胶囊', onClick: doCapsule,
                disabled: !partsList.length || !selectedCount || !!busy,
              }),
              h(ActionButton, {
                label: busy === 'propose' ? '记录中…' : '零件提案', onClick: doPropose,
                disabled: !partsList.length || !selectedCount || !!busy,
              }))),
          h(CapsuleNotice, { capsule }),
          proposalResult ? h(AlertCard, { tone: 'ok', title: '复用零件提案已记录' },
            h('div', { style: { fontSize: 11, lineHeight: 1.6 } },
              '新增 ' + (proposalResult.created_count || 0) + ' 个，复用已有 ' + (proposalResult.reused_count || 0)
              + ' 个；状态均为 proposed，未写入静态目录、不可安装且未启用。')) : null));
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
          eyebrow: '模型进化', title: '每日市场扫描',
          subtitle: '使用 DSH 已配置的 llm 与默认模型；插件只保存提示、运行结果与提案，不保存 API 密钥。',
          badge: evolution
            ? h(Chip, { color: evolution.llmReady ? T.green : T.amber }, evolution.llmReady ? '模型就绪' : '尚未配置')
            : h(Chip, null, '检查中…'),
          actions: h(ActionRow, null,
            ((evolution && evolution.lastRun) || evolutionRun || evolutionCapsule) ? h(ActionButton, {
              label: busy === 'evolution-capsule' ? '生成中…' : '生成进化胶囊',
              onClick: doEvolutionCapsule, disabled: !!busy, small: true,
              title: '把最近一次模型进化运行生成带出处与校验和的待审核胶囊',
            }) : null,
            h(ActionButton, {
              label: busy === 'evolution' ? '归纳中…' : '立即运行',
              onClick: doEvolution,
              disabled: !!busy || !evolution || !evolution.llmReady,
              small: true, tone: 'accent',
            })),
        }),
        evolution ? h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))', gap: 8 } },
          h(MiniStat, { label: '模型', value: evolution.model || '默认', hint: evolution.provider || '' }),
          h(MiniStat, { label: '每日调度', value: evolution.schedule && evolution.schedule.enabled ? evolution.schedule.time : '关闭', hint: (evolution.schedule && evolution.schedule.timeZone) || '' }),
          h(MiniStat, { label: '远程市场', value: (evolution.providers || []).length, hint: (evolution.providers || []).join(' · ') }),
          h(MiniStat, { label: '默认检索词', value: evolution.query || '—', hint: '每日扫描词' }),
          h(MiniStat, { label: '自动进化胶囊', value: evolution.stageCapsule === false ? '关闭' : '开启', hint: '仅暂存待审核胶囊' }),
          h(MiniStat, { label: '密钥入库', value: '否', hint: '由 DSH 模型服务持有' })) : null,
        evolutionCapsule ? h(CapsuleNotice, { capsule: evolutionCapsule, title: '进化胶囊已生成' }) : null,
        evolution && evolution.reason ? h(AlertCard, { tone: 'warn', title: '模型服务不可用' }, evolution.reason) : null,
        evolution && evolution.schedule && evolution.schedule.enabled && evolution.schedule.registration
          ? h('div', { style: { fontSize: 11, opacity: 0.68, lineHeight: 1.6 } },
            '调度状态：' + (evolution.schedule.registration.registered ? '已注册' : (evolution.schedule.registration.reason || '未注册')))
          : null,
        !evolutionRun && evolution && evolution.lastRun
          ? h(AlertCard, { tone: 'ok', title: '上一次运行（' + (evolution.lastRun.trigger || 'manual') + '）' },
            h('div', { style: { fontSize: 11, opacity: 0.7 } },
              (evolution.lastRun.ts || '') + ' · 检索词 ' + (evolution.lastRun.query || '—')
              + ' · 候选 ' + (evolution.lastRun.candidate_count || 0)
              + ' · 推荐 ' + ((evolution.lastRun.recommendations || []).length)),
            h('div', { style: { fontSize: 12, marginTop: 4, lineHeight: 1.65 } }, evolution.lastRun.summary || '（模型未给出摘要）'),
            evolution.lastRun.staged_capsule
              ? h('div', { style: { fontSize: 10.5, opacity: 0.68, marginTop: 4, overflowWrap: 'anywhere' } },
                '进化胶囊：' + (evolution.lastRun.staged_capsule.capsule_dir || evolution.lastRun.staged_capsule.capsule_id)
                + (evolution.lastRun.staged_capsule.deduplicated ? '（复用）' : '（新写入）'))
              : null,
            evolution.lastRun.capsule_error
              ? h('div', { style: { fontSize: 10.5, color: T.amber, marginTop: 4, overflowWrap: 'anywhere' } },
                '进化胶囊未生成：' + evolution.lastRun.capsule_error)
              : null,
            h('div', { style: { fontSize: 10.5, opacity: 0.62, marginTop: 4, overflowWrap: 'anywhere' } },
              '仅提案、未应用；运行产物：' + (evolution.lastRun.latest || '')))
          : null,
        evolutionRun ? h(AlertCard, { tone: 'ok', title: '本次模型提案' },
          h('div', { style: { fontSize: 12, lineHeight: 1.65 } }, evolutionRun.summary || '模型已返回候选排序。'),
          (evolutionRun.recommendations || []).length
            ? h('div', { style: { display: 'grid', gap: 6, marginTop: 7 } }, (evolutionRun.recommendations || []).map((item, index) => {
              const href = safeExternalUrl(item.html_url);
              return h('div', { key: (item.full_name || 'item') + index, style: { padding: '7px 8px', borderRadius: 8, background: T.surface2, border: '1px solid ' + T.border } },
                h('div', { style: { display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 11.5 } },
                  h('b', null, (index + 1) + '. ' + (item.full_name || item.source || '候选')),
                  h(Chip, { color: T.accent }, item.score == null ? '模型推荐' : String(item.score))),
                item.reason ? h('div', { style: { fontSize: 11, opacity: 0.75, marginTop: 3, lineHeight: 1.55 } }, item.reason) : null,
                href ? h('a', { href, target: '_blank', rel: 'noopener noreferrer', style: { fontSize: 11, color: T.accent, textDecoration: 'none' } }, '打开来源 ↗') : null);
            })) : h('div', { style: { fontSize: 11, marginTop: 5, color: T.amber } }, '模型未选出可验证的候选；请复查运行产物。'),
          (evolutionRun.provider_runs || []).some(row => !row.ok)
            ? h('div', { style: { display: 'grid', gap: 3, marginTop: 6 } },
              (evolutionRun.provider_runs || []).filter(row => !row.ok).map(row => h('div', {
                key: row.provider, style: { fontSize: 10.5, color: T.amber, overflowWrap: 'anywhere' },
              }, row.provider + ' 失败：' + (row.error || '未知错误')))) : null,
          evolutionRun.staged_capsule
            ? h('div', { style: { fontSize: 10.5, opacity: 0.7, marginTop: 6, overflowWrap: 'anywhere' } },
              '已自动暂存进化胶囊：' + (evolutionRun.staged_capsule.capsule_dir || evolutionRun.staged_capsule.capsule_id)
              + (evolutionRun.staged_capsule.deduplicated ? '（复用）' : ''))
            : null,
          evolutionRun.capsule_error
            ? h('div', { style: { fontSize: 10.5, color: T.amber, marginTop: 6, overflowWrap: 'anywhere' } },
              '进化胶囊未生成：' + evolutionRun.capsule_error)
            : null,
            evolutionRun.history_events
              ? h('div', { style: { fontSize: 10.5, opacity: 0.62, marginTop: 4 } },
                '参考历史账本事件 ' + evolutionRun.history_events + ' 条')
              : null,
            h('div', { style: { fontSize: 10.5, opacity: 0.62, marginTop: 4, overflowWrap: 'anywhere' } },
              '仅提案、未应用；运行产物：' + ((evolutionRun.artifact && evolutionRun.artifact.latest) || ''))) : null),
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
          h(MiniStat, { label: '记录', value: (kinds.apply || 0) + (kinds.rollback || 0) + (kinds.lesson || 0) }),
          h(MiniStat, { label: '胶囊', value: (kinds.capsule || 0) + (kinds['market-capsule'] || 0) + (kinds['evolution-capsule'] || 0) }),
          h(MiniStat, { label: '提案', value: kinds['part-proposal'] || 0 }),
          h(MiniStat, { label: '模型进化', value: kinds.evolution || 0 })) : null,
        h('div', { style: { fontSize: 11, opacity: 0.6 } }, '最近事件'),
        h('div', { style: { maxHeight: 360, overflow: 'auto', border: '1px solid ' + T.border, borderRadius: 10 } },
          events.length ? events.map(ev => {
            const kindColor = {
              search: T.accent, fetch: T.accent, dissect: T.green, plan: T.amber, lesson: T.amber, record: T.green,
              capsule: T.green, 'market-capsule': T.green, 'evolution-capsule': T.green,
              'part-proposal': T.amber, evolution: T.accent,
            }[ev.kind] || T.muted;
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
                : (ev.summary ? h('div', { style: { opacity: 0.62, marginTop: 2, overflowWrap: 'anywhere' } }, ev.summary) : null),
              (ev.refs && ev.refs.length) ? h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 4, fontSize: 10.5, opacity: 0.72 } },
                ev.refs.map((ref, refIndex) => {
                  const href = safeExternalUrl(ref);
                  return href
                    ? h('a', { key: refIndex, href, target: '_blank', rel: 'noopener noreferrer', style: { color: T.accent, textDecoration: 'none' } }, ref + ' ↗')
                    : h('span', { key: refIndex, style: { overflowWrap: 'anywhere' } }, ref);
                })) : null);
          }) : h('div', { style: { padding: 10, fontSize: 11, opacity: 0.6 } }, '尚无进化事件'))),
      h(Card, null,
        h(CardHeader, {
          eyebrow: '暂存区', title: '吸收胶囊', subtitle: '插件只生成带出处与 SHA-256 的待审核胶囊；入库由 WorkBuddy 用独立 CLI 完成。',
          badge: h(Chip, { color: capsules.length ? T.accent : T.muted }, capsules.length + ' 个'),
          actions: h(ActionRow, null,
            h(ActionButton, {
              label: busy === 'handoff' ? '生成中…' : 'WorkBuddy 交接', small: true, disabled: !!busy,
              onClick: doHandoff, title: '只读交接包：胶囊状态、零件提案摘要与精确 CLI 命令',
            }),
            h(ActionButton, {
              label: busy === 'capsules' ? '刷新中…' : '刷新', small: true, disabled: !!busy,
              onClick: () => run('capsules', loadCapsules),
            })),
        }),
        capsules.length
          ? h('div', { style: { display: 'grid', gap: 6, maxHeight: 280, overflow: 'auto' } },
            capsules.map(row => {
              const typeLabel = row.capsule_type === 'market-scan'
                ? '市场扫描' : (row.capsule_type === 'evolution' ? '模型进化' : '拆解');
              const sourceHref = safeExternalUrl((row.source || {}).url);
              const planCommand = 'python src/kb_viz_ingest.py plan "' + row.path
                + '" --kb-root <知识库根目录>';
              return h('div', {
                key: row.capsule_id + row.path, className: 'kbv-row',
                style: { padding: '7px 9px', border: '1px solid ' + T.border, borderRadius: 8, background: T.surface2 },
              },
                h('div', { style: { display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center', flexWrap: 'wrap' } },
                  h('b', { style: { fontSize: 11.5, overflowWrap: 'anywhere' } }, ((row.source || {}).name) || row.capsule_id),
                  h(Chip, { color: row.verified ? T.green : T.red },
                    row.verified ? typeLabel + ' · 已校验' : '校验失败')),
                row.verified ? h('div', { style: { display: 'flex', gap: 5, flexWrap: 'wrap', marginTop: 4 } },
                  row.parts ? h(Chip, null, '零件 ' + row.parts) : null,
                  row.entries ? h(Chip, null, '候选 ' + row.entries) : null,
                  row.recommendations ? h(Chip, null, '推荐 ' + row.recommendations) : null,
                  row.verified ? h(Chip, null, row.capsule_id) : null) : null,
                h('div', { style: { fontSize: 10.5, opacity: 0.65, marginTop: 3, overflowWrap: 'anywhere' } }, row.path),
                row.error ? h('div', { style: { fontSize: 10.5, color: T.red, marginTop: 3, overflowWrap: 'anywhere' } }, row.error) : null,
                h(ActionRow, { style: { marginTop: 5 } },
                  sourceHref ? h('a', {
                    href: sourceHref, target: '_blank', rel: 'noopener noreferrer', className: 'kbv-link',
                    style: { fontSize: 10.5, color: T.accent },
                  }, '来源 ↗') : null,
                  h(CopyTextButton, { text: planCommand, label: '复制 plan 命令', title: '复制 WorkBuddy dry-run 命令' })));
            }))
          : h('div', { style: { fontSize: 11, opacity: 0.65 } }, '尚无胶囊；可在“搜索候选”或“拆解”里生成。'),
        h('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginTop: 6 } },
          h('span', { style: { fontSize: 10.5, opacity: 0.62, lineHeight: 1.6, overflowWrap: 'anywhere', flex: '1 1 220px' } },
            'WorkBuddy 周期任务可先执行 kb_viz_ingest.py scan --capsules-dir <数据目录>/capsules --kb-root <知识库根目录> 查看待入库清单，再用 handoff 生成只读交接包。'),
          h(CopyTextButton, {
            text: 'python src/kb_viz_ingest.py handoff --data-dir <数据目录> --kb-root <知识库根目录>',
            label: '复制 handoff 命令',
          })),
        handoff ? h(AlertCard, { tone: handoff.ok === false ? 'warn' : 'ok', title: 'WorkBuddy 只读交接包' },
          h('div', { style: { fontSize: 11, lineHeight: 1.6, overflowWrap: 'anywhere' } },
            '胶囊：' + Object.entries(handoff.counts || {}).map(([key, value]) => key + ' ' + value).join(' · ')),
          h('div', { style: { fontSize: 11, lineHeight: 1.6, marginTop: 3 } },
            '零件提案：' + ((handoff.proposals && handoff.proposals.total) || 0)
            + '（proposed ' + ((handoff.proposals && handoff.proposals.proposed) || 0)
            + '，可安装 ' + ((handoff.proposals && handoff.proposals.installable) || 0) + '）'),
          h('div', { style: { fontSize: 10.5, opacity: 0.65, marginTop: 3, lineHeight: 1.6 } },
            '交接包只读：插件与交接命令都不会写知识库；仅 WorkBuddy 审核后显式执行 apply --apply。'),
          handoff.commands ? h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 5 } },
            handoff.commands.plan ? h(CopyTextButton, { text: handoff.commands.plan, label: '复制 plan 命令' }) : null,
            handoff.commands.apply ? h(CopyTextButton, { text: handoff.commands.apply, label: '复制 apply 命令' }) : null) : null) : null),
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

    return h('div', { style: { display: 'grid', gap: 8, minWidth: 0 } },
      h(Card, null,
        h(CardHeader, {
          eyebrow: '吞噬进化工作台', title: '从检索到复刻的工作台', subtitle: '搜索插件库 → 拆解功能 → 生成复刻计划 → 记录经验 → 产出知识库草案；所有产物仅写隔离目录。',
          badge: h(Chip, { color: statusColor }, busyLabel),
          actions: h(ActionButton, { label: busy === 'ledger' ? '刷新中…' : '刷新账本', small: true, onClick: () => run('ledger', loadLedger), disabled: !!busy }),
        })),
      error ? h(AlertCard, { tone: 'danger', title: '操作失败' },
        h('div', { style: { overflowWrap: 'anywhere' } }, error),
        h(ActionRow, { style: { marginTop: 6 } },
          h(ActionButton, { label: '重试搜索', small: true, onClick: doSearch, disabled: !!busy || !query.trim() }),
          h(ActionButton, { label: '刷新账本', small: true, onClick: () => run('ledger', loadLedger), disabled: !!busy }))) : null,
      h('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-start', minWidth: 0 } },
        h('div', { style: { flex: '0 1 210px', minWidth: 170, display: 'grid', gap: 8 } },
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
        h('div', { style: { flex: '1 1 420px', minWidth: 0, display: 'grid', gap: 8 } }, stageContent)),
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

  // ===== vendored dsh-wiki-notes@1.16.0 client (MIT, xyzOvO), embedded inside dsh-kb-viz =====
  // Left sidebar/main panel registrations were removed; the knowledge-base UI is mounted as a tab in our single panel.
  const __wikiNotesModule = (function (require) {

    var module = { exports: {} }
    var exports = module.exports

    var React = require('react')
    var h = React.createElement
    var useCallback = React.useCallback
    var useEffect = React.useEffect
    var useState = React.useState
    var useMemo = React.useMemo || function (factory) { return factory() }
    // 页签左右键导航：三处 tablist 共用一套键位，Home/End 也顺手支持。
    function tabKeyNav(event, current, ids, onSelect) {
      if (!event || typeof event.key !== 'string') return
      var index = ids.indexOf(current)
      var next = null
      if (event.key === 'ArrowLeft') next = ids[(index - 1 + ids.length) % ids.length]
      else if (event.key === 'ArrowRight') next = ids[(index + 1) % ids.length]
      else if (event.key === 'Home') next = ids[0]
      else if (event.key === 'End') next = ids[ids.length - 1]
      if (next === null || next === current) return
      if (typeof event.preventDefault === 'function') event.preventDefault()
      onSelect(next)
    }
    // 只为「同一时刻只允许一个操作」，真 React 一定有 useRef；测试 stub 没有时退回一个普通盒子。
    var useRef = React.useRef || function (value) {
      return { current: value }
    }

    var API = '/api/wiki-notes'

    // 请求最长等多久。宿主卡住时按钮不能永远停在「保存中…」。
    var TIMEOUT_MS = 15000
    // 扫一个库要读磁盘，给它比普通请求更长的耐心。
    var SCAN_TIMEOUT_MS = 60000

    /* ------------------------------ HTTP ------------------------------ */

    function readJson(res) {
      return res.text().then(function (text) {
        var data = null
        try {
          data = text === '' ? null : JSON.parse(text)
        } catch (error) {
          data = null
        }
        if (!res.ok) {
          var message = data && data.error ? data.error : 'HTTP ' + res.status
          var failure = new Error(message)
          failure.status = res.status
          throw failure
        }
        return data
      })
    }

    /**
     * fetch + 超时。没有超时的话，宿主一旦不回话，busy 永远是 true，
     * 整个设置页所有按钮都会锁死，用户只能重开窗口。
     */
    function apiFetch(path, init, timeoutMs) {
      var ms = typeof timeoutMs === 'number' && timeoutMs > 0 ? timeoutMs : TIMEOUT_MS
      var controller = typeof AbortController === 'function' ? new AbortController() : null
      var options = {}
      Object.keys(init).forEach(function (key) {
        options[key] = init[key]
      })
      if (controller !== null) options.signal = controller.signal
      var timer =
        controller === null
          ? null
          : setTimeout(function () {
              controller.abort()
            }, ms)
      function done() {
        if (timer !== null) clearTimeout(timer)
      }
      return fetch(API + path, options).then(
        function (res) {
          return readJson(res).then(
            function (data) {
              done()
              return data
            },
            function (error) {
              done()
              throw error
            },
          )
        },
        function (error) {
          done()
          if (error !== null && error !== undefined && error.name === 'AbortError') {
            var failure = new Error('宿主 ' + Math.round(ms / 1000) + ' 秒没有响应。确认 DSH 还在运行，或稍后再试。')
            failure.timeout = true
            throw failure
          }
          throw error
        },
      )
    }

    function apiGet(path, timeoutMs) {
      return apiFetch(path, { cache: 'no-store' }, timeoutMs)
    }

    function apiPost(path, body, timeoutMs) {
      return apiFetch(
        path,
        {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(body || {}),
        },
        timeoutMs,
      )
    }

    /* ------------------------------ 小组件 ------------------------------ */

    function Stat(props) {
      return h(
        'div',
        { className: 'wn-stat' + (props.tone ? ' wn-stat-' + props.tone : ''), title: props.hint || undefined },
        h('div', { className: 'wn-stat-value' }, props.value),
        h('div', { className: 'wn-stat-label' }, props.label),
      )
    }

    function Notice(props) {
      if (!props.message) return null
      var tone = props.tone || 'info'
      var mark = tone === 'ok' ? '✓' : tone === 'err' ? '!' : tone === 'warn' ? '!' : 'i'
      return h(
        'div',
        { className: 'wn-notice wn-notice-' + tone },
        h('span', { className: 'wn-notice-mark' }, mark),
        h('span', { className: 'wn-notice-text' }, props.message),
      )
    }

    function sourceTone(source) {
      // inline 与 env 一样是「设置页改不动」的覆盖来源，不能报成绿色的 ok
      if (source === 'env' || source === 'inline') return 'warn'
      if (source === 'default') return 'muted'
      if (source === 'unset') return 'warn'
      return 'ok'
    }

    /** 错误码分流：同一句「请求失败」在 400/403/500 下该做的事不一样。 */
    function callsErrorHint(status) {
      if (status === 400) return '配置或参数没过：去「概览」页检查知识库路径。'
      if (status === 403) return '这个操作只接受本机页面发起：回到当前 DSH 页面再试。'
      if (status === 500) return '宿主侧出错：稍等重试，或看宿主日志。'
      return ''
    }

    /** 字节数说人话：覆盖诊断里「读进来多少」比页数更能说明问题。 */
    function bytesLabel(value) {
      var bytes = typeof value === 'number' && value > 0 ? value : 0
      if (bytes === 0) return '0 KB'
      if (bytes < 1024) return bytes + ' B'
      if (bytes < 1024 * 1024) return Math.round(bytes / 1024) + ' KB'
      return (bytes / 1024 / 1024).toFixed(1) + ' MB'
    }

    /** ISO 时间转本机「月-日 时:分」；空值或坏值不编时间，直接给一个短横。 */
    function shortTime(iso) {
      if (typeof iso !== 'string' || iso === '') return '—'
      var date = new Date(iso)
      if (isNaN(date.getTime())) return '—'
      function pad(value) {
        return value < 10 ? '0' + value : String(value)
      }
      return pad(date.getMonth() + 1) + '-' + pad(date.getDate()) + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes())
    }

    /* ------------------------------ 设置页 ------------------------------ */

    function WikiNotesSection(props) {
      var stateTuple = useState(null)
      var state = stateTuple[0]
      var setState = stateTuple[1]

      var draftTuple = useState('')
      var draft = draftTuple[0]
      var setDraft = draftTuple[1]

      // 首帧就是 'load'：否则刷新回来之前会先闪一下「未连接宿主」。
      var busyTuple = useState('load')
      var busy = busyTuple[0]
      var setBusy = busyTuple[1]

      // 同一时刻只允许一个操作。busy 是 state，连点两下时闭包里读到的还是旧值，
      // 两次请求会一起发出去；用一个同步的盒子挡住。
      var busyRef = useRef('')

      // 清掉配置要按两次：第一次只把按钮变成「确认清掉？」，4 秒内不确认就复原。
      var confirmResetTuple = useState(false)
      var confirmReset = confirmResetTuple[0]
      var setConfirmReset = confirmResetTuple[1]

      var noticeTuple = useState(null)
      var notice = noticeTuple[0]
      var setNotice = noticeTuple[1]

      var probeTuple = useState(null)
      var probe = probeTuple[0]
      var setProbe = probeTuple[1]

      // 测试结果单独存在这里：只贴着「测试」那条操作栏显示，不跟保存/重扫的提示混在一起。
      var probeNoteTuple = useState(null)
      var probeNote = probeNoteTuple[0]
      var setProbeNote = probeNoteTuple[1]

      // 提示词草稿：只在首次读状态时初始化，之后由用户编辑/保存推动，
      // 免得「保存路径」时把正在编辑的提示词打回服务端旧值。
      var promptTuple = useState(null)
      var promptDraft = promptTuple[0]
      var setPromptDraft = promptTuple[1]

      // 原文层目录草稿：和 promptDraft 同一个道理 —— 首次读状态初始化，
      // 之后保存库路径时不重置，免得把正在编辑的原文层路径打回去。
      var rawDraftTuple = useState(null)
      var rawDraft = rawDraftTuple[0]
      var setRawDraft = rawDraftTuple[1]

      // 页内视图：概览（路径、体检、提示词）与调用记录。
      // 不做成两个一级入口 —— 它们回答的是同一个问题「这个库现在怎么样」，
      // 拆成两个左侧入口只会让人多点一次，还得判断该进哪个。
      var tabTuple = useState('overview')
      var tab = tabTuple[0]
      var setTab = tabTuple[1]

      var apply = useCallback(function (data) {
        setState(data)
        setDraft(data && typeof data.root === 'string' ? data.root : '')
      }, [])

      var refresh = useCallback(
        function () {
          setBusy('load')
          // 读状态可能会当场扫一遍库，给它和「测试」一样长的耐心。
          return apiGet('/state', SCAN_TIMEOUT_MS)
            .then(function (data) {
              apply(data)
              setPromptDraft(function (current) {
                return current === null ? data.prompt || { enabled: true, override: '', extra: '' } : current
              })
              setRawDraft(function (current) {
                return current === null ? (data.rawRoot || '') : current
              })
              return data
            })
            .catch(function (error) {
              setNotice({ tone: 'err', text: '读状态失败：' + error.message })
            })
            .then(function () {
              setBusy('')
            })
        },
        [apply],
      )

      useEffect(
        function () {
          refresh()
        },
        [refresh],
      )

      // 统一管 busy 与异常。成功文案由各 handler 自己给 —— 早先这里塞一句通用
      // describe，会把 handler 刚写进去的「保存失败」错误提示盖成成功，必须各管各的。
      function run(kind, task) {
        // 上一个操作还没回来，就当这次点击不存在——比让两个请求互相覆盖安全。
        if (busyRef.current !== '') return Promise.resolve(null)
        busyRef.current = kind
        setBusy(kind)
        setNotice(null)
        return Promise.resolve()
          .then(function () {
            return task()
          })
          .catch(function (error) {
            setNotice({ tone: 'err', text: error.message })
            return null
          })
          .then(function (data) {
            busyRef.current = ''
            setBusy('')
            return data
          })
      }

      function onSavePrompt() {
        run('prompt', function () {
          return apiPost('/prompt', promptDraft).then(function (data) {
            setState(data)
            setPromptDraft(data.prompt)
            setNotice({ tone: 'ok', text: '提示词已保存，下一回合生效。' })
          })
        })
      }

      function onCheck() {
        if (busyRef.current !== '') return null
        var target = draft.trim()
        setProbe(null)
        if (target === '') {
          setProbeNote({ tone: 'warn', text: '输入框是空的——先填一个笔记目录。' })
          return null
        }
        // 点下去立刻给一句反馈：否则请求慢或失败时，界面看起来像「点了没反应」。
        setProbeNote({ tone: '', text: '正在扫描：' + target + ' …' })
        return run('check', function () {
          return apiPost('/check', { root: target }, SCAN_TIMEOUT_MS).then(
            function (result) {
              setProbe(result)
              if (result && result.ok === true) {
                var stats = result.stats || {}
                setProbeNote({
                  tone: 'ok',
                  text:
                    // 这里的 resources 数的是「类型: 资料」的页数，不是原始资料份数 ——
                    // 写成「N 份资料」会让人以为库里只有 N 份原文（份数在每页的「来源数量」里）。
                    '这条路径能扫：' + (stats.pages || 0) + ' 页 / 其中资料页 ' + (stats.resources || 0) + ' 个（' + (result.ms || 0) + ' ms）',
                })
              } else {
                setProbeNote({ tone: 'err', text: (result && result.error) || '这个路径扫不出页面' })
              }
              return result
            },
            function (error) {
              setProbeNote({ tone: 'err', text: '这次没测成：' + error.message })
              throw error
            },
          )
        })
      }

      function onSave() {
        var target = draft.trim()
        // 空输入框直接提交等于「把配置写成空」＝删掉库路径。这条口子必须堵在客户端，
        // 光靠服务端「显式传空串才清」挡不住——用户清空输入框再点保存，传的就是空串。
        if (target === '') {
          setNotice({
            tone: 'err',
            text: '输入框是空的。想换库就填新路径；想清掉已保存的路径，请点右边那个「清掉配置」。',
          })
          return
        }
        run('save', function () {
          return apiPost('/save', { root: target }, SCAN_TIMEOUT_MS).then(function (data) {
            // 服务端拒绝保存（路径扫不出页面）时不会落盘，也不该改输入框里的草稿
            if (data && data.ok === false && data.saved === false) {
              setNotice({ tone: 'err', text: '没有保存：' + (data.error || '这个路径扫不出页面') })
              return data
            }
            apply(data)
            setProbe(null)
            if (data && data.ok === false) {
              setNotice({ tone: 'err', text: '已保存，但这个路径读不出来：' + (data.error || '未知错误') })
            } else {
              var stats = (data && data.stats) || {}
              // profile 的 config.root / 环境变量优先级高于配置文件：写盘成功不等于生效。
              // 不说清，用户会一直改设置页里的路径，却怎么都换不掉库。
              if (data && (data.source === 'inline' || data.source === 'env')) {
                setNotice({ tone: 'warn', text: '已保存，但当前生效路径仍被' + (data.source === 'inline' ? '插件 config.root' : '环境变量 DSH_WIKI_ROOT') + '覆盖，设置页改的路径还没生效；要换库请改对应的配置。' })
              } else {
                setNotice({ tone: 'ok', text: '已保存并生效：扫描到 ' + (stats.pages || 0) + ' 页' })
              }
            }
            return data
          })
        })
      }

      function onRescan() {
        run('scan', function () {
          return apiPost('/rescan', {}, SCAN_TIMEOUT_MS).then(function (data) {
            // 只更新 state，不碰 draft —— 用户可能正在输入另一个路径
            setState(data)
            var stats = (data && data.stats) || {}
            setNotice({ tone: 'ok', text: '已重新扫描：' + (stats.pages || 0) + ' 页' })
            return data
          })
        })
      }

      function onSaveRaw() {
        // 原文层允许显式保存空串（=关闭线索回指），所以这里不像 onSave 那样堵空值。
        var target = (rawDraft === null ? '' : rawDraft).trim()
        run('raw-save', function () {
          return apiPost('/save-raw-root', { rawRoot: target }).then(function (data) {
            // 服务端校验没过（路径打不开 / 不是目录）时不落盘，也不动草稿。
            if (data && data.ok === false && data.saved === false) {
              setNotice({ tone: 'err', text: '没有保存：' + (data.error || '这个路径不可用') })
              return data
            }
            setState(data)
            setRawDraft(data && typeof data.rawRoot === 'string' ? data.rawRoot : target)
            if (data && data.envOverride) {
              setNotice({ tone: 'warn', text: '已保存，但环境变量 DSH_WIKI_RAW_ROOT 正在覆盖它：' + (data.note || '要生效请先取消环境变量。') })
            } else if (target === '') {
              setNotice({ tone: 'ok', text: '已关闭原文层线索回指。' })
            } else {
              setNotice({ tone: 'ok', text: '原文层目录已保存，提纯层零命中时会去这里找线索。' })
            }
            return data
          })
        })
      }

      function onReset() {
        if (busyRef.current !== '') return
        // 第一下只是上膛：这个按钮点错了要重配一遍，值得多问一句。
        if (!confirmReset) {
          setConfirmReset(true)
          setNotice({ tone: 'warn', text: '再点一次「确认清掉？」才会删掉配置里的库路径（笔记本身不受影响）。' })
          setTimeout(function () {
            setConfirmReset(false)
          }, 4000)
          return
        }
        setConfirmReset(false)
        run('save', function () {
          return apiPost('/save', { root: '' }).then(function (data) {
            apply(data)
            setProbe(null)
            setNotice({ tone: 'ok', text: '已清掉配置文件，回到上一层（环境变量或内置默认）' })
            return data
          })
        })
      }

      var stats = (state && state.stats) || {}
      var savedRoot = state && typeof state.savedRoot === 'string' ? state.savedRoot : ''
      var envRoot = state && typeof state.envRoot === 'string' ? state.envRoot : ''
      var savedRawRoot = state && typeof state.rawRoot === 'string' ? state.rawRoot : ''
      var envRawRoot = state && typeof state.envRawRoot === 'string' ? state.envRawRoot : ''
      var changed = state !== null && draft.trim() !== (state.root || '')
      var rawChanged = state !== null && rawDraft !== null && (rawDraft || '').trim() !== savedRawRoot
      // 空状态：一次都没配过库路径（区别于「配了但扫不到」——那是另一条提示）
      var isUnset = state !== null && (state.source === 'unset' || state.root === '')

      var head = h(
        'div',
        { className: 'wn-head' },
        h(
          'div',
          { className: 'wn-head-row' },
          h('div', { className: 'wn-title' }, '知识库'),
          // 设置页负责「配」，日常查在左侧栏那一页。给一条明路，别让人自己找。
          props !== null && props !== undefined && typeof props.openPanel === 'function'
            ? h(
                'button',
                {
                  type: 'button',
                  className: 'wn-btn wn-head-action',
                  onClick: function () {
                    props.openPanel()
                  },
                },
                '打开知识库页',
              )
            : null,
        ),
        h(
          'div',
          { className: 'wn-sub' },
          '模型通过 wiki_recall 工具检索这个库（只读）。这里只改「库在哪」，不改「怎么检索」。',
        ),
      )

      // 页签做成真正的 tablist：读屏软件才会报「第 2 个，共 2 个，已选中」，
      // 而不是两个没有关系的按钮。
      var SETTINGS_TAB_IDS = ['overview', 'calls']
      var tabs = h(
        'div',
        { className: 'wn-tabs', role: 'tablist', 'aria-label': '知识库设置分页' },
        h(
          'button',
          {
            type: 'button',
            role: 'tab',
            id: 'wn-settings-tab-overview',
            'aria-controls': 'wn-settings-tabpanel-overview',
            'aria-selected': tab === 'overview',
            className: tab === 'overview' ? 'wn-tab wn-tab-on' : 'wn-tab',
            onClick: function () {
              setTab('overview')
            },
            onKeyDown: function (event) {
              tabKeyNav(event, tab, SETTINGS_TAB_IDS, setTab)
            },
          },
          '概览',
        ),
        h(
          'button',
          {
            type: 'button',
            role: 'tab',
            id: 'wn-settings-tab-calls',
            'aria-controls': 'wn-settings-tabpanel-calls',
            'aria-selected': tab === 'calls',
            className: tab === 'calls' ? 'wn-tab wn-tab-on' : 'wn-tab',
            onClick: function () {
              setTab('calls')
            },
            onKeyDown: function (event) {
              tabKeyNav(event, tab, SETTINGS_TAB_IDS, setTab)
            },
          },
          '调用记录',
        ),
      )

      var overview = h(
        'div',
        {
          className: 'wn-root',
          role: 'tabpanel',
          id: 'wn-settings-tabpanel-overview',
          'aria-labelledby': 'wn-settings-tab-overview',
        },

        head,
        tabs,

        state === null
          ? h(
              'div',
              { className: 'wn-loading' },
              h('span', { className: 'wn-dim' }, busy === 'load' ? '读取中…' : '未连接宿主（插件没启动或 API 不可达）'),
              busy === 'load' ? null : h('button', { className: 'wn-btn', onClick: refresh }, '重试'),
            )
          : h(
              'div',
              { className: 'wn-statusbar' },
              h('span', { className: 'wn-dot ' + (state.watch === 'on' ? 'wn-dot-on' : 'wn-dot-off') }),
              h(
                'span',
                null,
                state.watch === 'on' ? '实时同步：改完笔记立刻可见' : '未监听目录：改完笔记最多 30 秒后生效',
              ),
              (state.stats && (state.stats.pages || 0) > 0)
                ? h(
                    'span',
                    { className: 'wn-statusbar-extra' },
                    '· 扫描 ' + state.stats.pages + ' 页 / ' + (state.stats.scannedMs || 0) + ' ms',
                  )
                : null,
            ),

        state === null
          ? null
          : h(
              'div',
              { className: 'wn-stats' },
              h(Stat, { value: stats.pages || 0, label: '页面' }),
              h(Stat, { value: stats.resources || 0, label: '资料' }),
              h(Stat, {
                value: stats.brokenPages || 0,
                label: '有红链的页',
                tone: (stats.brokenPages || 0) > 0 ? 'warn' : '',
                hint: '红链 = 笔记里提到、但库里还没有对应页面的双链。数量多说明有概念只被引用、还没成页。',
              }),
            ),

        // 覆盖诊断：发现多少、读到多少、漏在哪 —— 一行说清分母，不用猜。
        state !== null && (stats.pages || 0) > 0
          ? h(
              'div',
              { className: 'wn-cov' },
              h(
                'span',
                { className: 'wn-cov-item' },
                '发现 ' + (stats.discovered || 0) + ' 个文件 → 读到 ' + stats.pages + ' 页 / ' + (stats.sections || 0) + ' 小节',
              ),
              h('span', { className: 'wn-cov-item' }, bytesLabel(stats.bytes)),
              (stats.skipped || 0) > 0 ? h('span', { className: 'wn-cov-item' }, '跳过 ' + stats.skipped + '（index/log/下划线开头）') : null,
              (stats.unreadable || 0) > 0
                ? h('span', { className: 'wn-cov-item wn-cov-warn' }, '读不了 ' + stats.unreadable + ' 个')
                : null,
              (stats.oversized || 0) > 0
                ? h('span', { className: 'wn-cov-item wn-cov-warn' }, '超大未读 ' + stats.oversized + ' 个')
                : null,
              (stats.failuresTotal || 0) > 0
                ? h('span', { className: 'wn-cov-item wn-cov-warn' }, '目录/stat 失败 ' + stats.failuresTotal)
                : null,
              stats.newestMtime
                ? h('span', { className: 'wn-cov-item' }, '最新修改 ' + shortTime(stats.newestMtime))
                : null,
              stats.scannedAt
                ? h(
                    'span',
                    { className: 'wn-cov-item' },
                    '扫描于 ' + shortTime(stats.scannedAt) + ' · ' + (stats.scannedMs || 0) + ' ms',
                  )
                : null,
              h('span', { className: 'wn-cov-item wn-cov-path', title: '实际被扫描的目录' }, state.scannedRoot || state.root || ''),
            )
          : null,

        (state !== null && state.scale) ? h('div', { className: 'wn-scale' }, state.scale) : null,

        (state !== null && Array.isArray(state.topics) && state.topics.length > 0)
          ? h(
              'div',
              { className: 'wn-topics' },
              h('div', { className: 'wn-topics-label' }, '模型每回合会看到这些主题词，沾到它们的问题它会自己来查库：'),
              h(
                'div',
                { className: 'wn-chips' },
                state.topics.map((item) =>
                  h('span', { key: item.tag, className: 'wn-chip' }, item.tag + ' \u00d7' + item.count),
                ),
              ),
            )
          : null,

        (state !== null && !isUnset && (stats.pages || 0) > 0 && !(Array.isArray(state.topics) && state.topics.length > 0))
          ? h(Notice, { tone: 'warn', message: '这些页都没有 标签 字段——模型不会自己想起查库，只能由你每次说「我笔记里」。' })
          : null,

        (state !== null && Array.isArray(state.topics) && state.topics.length > 0 && state.topicFilter)
          ? h(
              'label',
              { className: 'wn-toggle' },
              h('input', {
                type: 'checkbox',
                checked: state.topicFilter.minCount >= 2,
                disabled: busy !== '',
                onChange: function (event) {
                  var next = { minCount: event.target.checked ? 2 : 1, stopwords: state.topicFilter.stopwords !== false }
                  setBusy('topics')
                  setNotice(null)
                  apiPost('/topics', next)
                    .then(function (data) {
                      setState(data)
                      setNotice({ tone: 'ok', text: next.minCount >= 2 ? '已只统计出现 ≥2 次的标签。' : '已放开：出现一次的标签也参与排名。' })
                    })
                    .catch(function (error) { setNotice({ tone: 'err', text: '保存失败：' + error.message }) })
                    .then(function () { setBusy('') })
                },
              }),
              h('span', {}, '只统计出现 ≥2 次的标签'),
              h('span', { className: 'wn-hint wn-hint-dim' }, '（挡掉只属于一篇笔记的专有名词，以及 meta 这类结构页标签）'),
              (state.topicFilter.fallback === true && state.topicFilter.minCount >= 2)
                ? h('span', { className: 'wn-hint wn-hint-warn' }, '这个库的标签全都只出现过一次，阈值这次没生效（否则一个主题词都剩不下）。')
                : null,
            )
          : null,

        (state !== null && state.ok === false)
          ? h(Notice, { tone: 'err', message: '当前库读不出来：' + (state.error || '未知错误') })
          : null,

        (state !== null && !isUnset && (stats.pages || 0) === 0)
          ? h(Notice, { tone: 'warn', message: '这个路径里没扫到任何 .md 页面 —— 确认它指向的是笔记目录本身，而不是它的上一级。' })
          : null,

        (state !== null && state.scannedRoot && state.scannedRoot !== state.root)
          ? h(Notice, { tone: 'warn', message: '这个路径本身不是知识层，实际读的是它里面的：' + state.scannedRoot })
          : null,

        // 只读检索面板：让人自己检查「模型会查到什么」，不用问模型。
        // 库没配好也照常显示 —— 它自己会把错误说出来，不连累上面那些配置区。
        h(
          'div',
          { className: 'wn-card' },
          h(
            'div',
            { className: 'wn-card-head' },
            h('span', { className: 'wn-card-title' }, '试一试检索'),
            h('span', { className: 'wn-badge wn-badge-muted' }, '只读'),
          ),
          h(WikiSearchPanel, { compact: false }),
        ),

        state === null
          ? null
          : h(
              'div',
              { className: 'wn-card' + (isUnset ? ' wn-card-empty' : '') },
              h(
                'div',
                { className: 'wn-card-head' },
                h('span', { className: 'wn-card-title' }, isUnset ? '还没配置' : '当前生效'),
                h(
                  'span',
                  { className: 'wn-badge wn-badge-' + sourceTone(state.source) },
                  state.sourceLabel || state.source || '',
                ),
              ),

              isUnset
                ? h(
                    'div',
                    { className: 'wn-steps' },
                    h('div', { className: 'wn-step' }, h('span', { className: 'wn-step-n' }, '1'), '填一个放着 .md 笔记的目录（是它本身，不是上一级）'),
                    h('div', { className: 'wn-step' }, h('span', { className: 'wn-step-n' }, '2'), '点「测试」—— 只看能扫出多少页，不会改动任何东西'),
                    h('div', { className: 'wn-step' }, h('span', { className: 'wn-step-n' }, '3'), '点「保存并生效」，之后模型就能查这个库了'),
                  )
                : h('div', { className: 'wn-path' }, state.root || '（空）'),

              h(
                'div',
                { className: 'wn-field-row' },
                h('input', {
                  className: 'wn-input',
                  value: draft,
                  spellCheck: false,
                  'aria-label': '知识库目录路径',
                  placeholder: '例如 /home/me/notes 或 <你的库根目录>\\知识层-wiki',
                  onChange: function (event) {
                    setDraft(event.target.value)
                    // 换了路径，上一次「扫不出页面」的结论就不再指同一个东西了。
                    setProbe(null)
                    setProbeNote(null)
                    setConfirmReset(false)
                  },
                  onKeyDown: function (event) {
                    if (event.key === 'Enter' && busy === '') onCheck()
                  },
                }),
              ),

              h(
                'div',
                { className: 'wn-actions' },
                h('button', { className: 'wn-btn', disabled: busy !== '', onClick: onCheck }, busy === 'check' ? '测试中…' : '测试'),
                h(
                  'button',
                  {
                    className: 'wn-btn wn-btn-primary',
                    disabled: busy !== '' || (!changed && draft.trim() === (state.root || '')),
                    onClick: onSave,
                  },
                  busy === 'save' ? '保存中…' : changed ? '保存并生效' : '已保存',
                ),
                h('button', { className: 'wn-btn', disabled: busy !== '', onClick: onRescan }, busy === 'scan' ? '扫描中…' : '重新扫描'),
                h('span', { className: 'wn-actions-spacer' }),
                savedRoot !== ''
                  ? h(
                      'button',
                      {
                        className: 'wn-btn wn-btn-ghost' + (confirmReset ? ' wn-btn-danger' : ''),
                        disabled: busy !== '',
                        onClick: onReset,
                      },
                      confirmReset ? '确认清掉？' : '清掉配置',
                    )
                  : null,
              ),

              (probeNote || (probe && probe.ok === true && (probe.stats || probe.hint)))
                ? h(
                    'div',
                    { className: 'wn-probe-box' },
                    probeNote ? h(Notice, { tone: probeNote.tone, message: probeNote.text }) : null,
                    (probe && probe.ok === true && probe.stats)
                      ? h(
                          'div',
                          { className: 'wn-chips' },
                          h('span', { className: 'wn-chip' }, (probe.stats.pages || 0) + ' 页'),
                          h('span', { className: 'wn-chip' }, (probe.stats.resources || 0) + ' 资料页'),
                          h(
                            'span',
                            { className: 'wn-chip' + ((probe.stats.brokenPages || 0) > 0 ? ' wn-chip-warn' : '') },
                            (probe.stats.brokenPages || 0) + ' 页有红链',
                          ),
                          h('span', { className: 'wn-chip wn-chip-dim' }, (probe.ms || 0) + ' ms'),
                        )
                      : null,
                    (probe && probe.ok === true && probe.hint) ? h(Notice, { tone: 'warn', message: probe.hint }) : null,
                  )
                : null,

              promptDraft === null
                ? null
                : h(
                    'div',
                    { className: 'wn-prompt' },
                    h(
                      'label',
                      { className: 'wn-prompt-head' },
                      h('input', {
                        type: 'checkbox',
                        checked: promptDraft.enabled !== false,
                        onChange: function (event) {
                          setPromptDraft({ enabled: event.target.checked, override: promptDraft.override, extra: promptDraft.extra })
                        },
                      }),
                      '每回合注入一段提示词，让模型自己知道该来查库',
                    ),
                    h('div', { className: 'wn-hint' }, '关掉后不占上下文，但模型只在你说「我笔记里」时才会查。'),
                    h('textarea', {
                      className: 'wn-textarea',
                      rows: 3,
                      maxLength: 600,
                      'aria-label': '覆盖整段注入文案（留空则用自动生成的主题词行）',
                      disabled: promptDraft.enabled === false,
                      value: promptDraft.override,
                      placeholder: '留空 = 自动用下面这段（按标签算出来的）',
                      onChange: function (event) {
                        setPromptDraft({ enabled: promptDraft.enabled, override: event.target.value, extra: promptDraft.extra })
                      },
                    }),
                    h('textarea', {
                      className: 'wn-textarea',
                      rows: 2,
                      maxLength: 600,
                      'aria-label': '追加一句提示词',
                      disabled: promptDraft.enabled === false,
                      value: promptDraft.extra,
                      placeholder: '追加一句（可选），例如：不确定时先查库再回答',
                      onChange: function (event) {
                        setPromptDraft({ enabled: promptDraft.enabled, override: promptDraft.override, extra: event.target.value })
                      },
                    }),
                    h('div', { className: 'wn-preview-label' }, '现在实际注入的是：'),
                    h(
                      'pre',
                      { className: 'wn-preview' },
                      state && state.topicPreview
                        ? state.topicPreview
                        : state && state.prompt && state.prompt.enabled === false
                          ? '（空——提示词开关是关的，模型不会看到这段）'
                          : '（空——这个库的页面没有 标签 或 tags 字段，没有主题词可用）',
                    ),
                    h(
                      'div',
                      { className: 'wn-actions' },
                      h(
                        'button',
                        { className: 'wn-btn', disabled: busy !== '', onClick: onSavePrompt },
                        busy === 'prompt' ? '保存中…' : '保存提示词',
                      ),
                      h('span', { className: 'wn-actions-spacer' }),
                      h('span', { className: 'wn-hint' }, '（预览是上一次扫描的结果，保存后刷新即更新；两段各上限 600 字，超了会被截断）'),
                    ),
                  ),

              // 原文层目录卡片：提纯层零命中时的线索回指源。后端 /save-raw-root 早已备好，
              // 这里补上入口，把 README 承诺的「设置页原文层目录一栏」闭环。
              state === null
                ? null
                : h(
                    'div',
                    { className: 'wn-card' },
                    h(
                      'div',
                      { className: 'wn-card-head' },
                      h('span', { className: 'wn-card-title' }, '原文层目录（可选）'),
                      h('span', { className: 'wn-badge wn-badge-muted' }, '线索回指'),
                    ),
                    h('div', { className: 'wn-hint' }, '提纯层零命中时，去这个目录按词频找相关原文，只在结果里标出「文件 + 小节」当定位线索——不算命中，引用前仍要读原文核对。'),
                    h(
                      'div',
                      { className: 'wn-field-row' },
                      h('input', {
                        className: 'wn-input',
                        value: rawDraft === null ? '' : rawDraft,
                        spellCheck: false,
                        'aria-label': '原文层目录路径（留空则关闭线索回指）',
                        placeholder: '填装着 .md 原文的文件夹；留空 = 关闭',
                        onChange: function (event) {
                          setRawDraft(event.target.value)
                        },
                        onKeyDown: function (event) {
                          if (event.key === 'Enter' && busy === '') onSaveRaw()
                        },
                      }),
                    ),
                    h(
                      'div',
                      { className: 'wn-actions' },
                      h(
                        'button',
                        {
                          className: 'wn-btn wn-btn-primary',
                          disabled: busy !== '' || !rawChanged,
                          onClick: onSaveRaw,
                        },
                        busy === 'raw-save' ? '保存中…' : rawChanged ? '保存' : '已保存',
                      ),
                      h('span', { className: 'wn-hint wn-hint-dim' }, '留空并保存 = 关闭线索回指'),
                    ),
                    envRawRoot !== ''
                      ? h(Notice, { tone: 'warn', message: '环境变量 DSH_WIKI_RAW_ROOT 正在覆盖它（' + envRawRoot + '），这里保存的值不会生效；要换请先取消环境变量。' })
                      : null,
                  ),

              h(Notice, { tone: notice && notice.tone, message: notice && notice.text }),

              envRoot !== ''
                ? h(Notice, { tone: 'warn', message: '环境变量 DSH_WIKI_ROOT 正在覆盖这个值（' + envRoot + '），保存也盖不过它。' })
                : null,

              state && state.inlineRoot
                ? h(Notice, { tone: 'warn', message: '插件 profile 里的 config.root 正在覆盖这个值（' + state.inlineRoot + '），保存也盖不过它；要换库请改 profile 配置。' })
                : null,

              h(
                'details',
                { className: 'wn-details' },
                h('summary', null, '配置来源与优先级'),
                h(
                  'div',
                  { className: 'wn-details-body' },
                  h('div', { className: 'wn-hint' }, '当前值来自：' + (state.sourceLabel || '?')),
                  h('div', { className: 'wn-hint' }, '配置文件：' + (state.configFile || '?')),
                  savedRoot !== ''
                    ? h('div', { className: 'wn-hint' }, '文件里的值：' + savedRoot)
                    : h('div', { className: 'wn-hint' }, '还没有配置文件，保存后会写一个。'),
                  h(
                    'div',
                    { className: 'wn-hint' },
                    '内置默认：' + (state.defaultRoot || '（空，等建议位置建出来才生效）') +
                      (state.suggestedRoot ? ' · 建议放 ' + state.suggestedRoot + '（数据盘，不占工作区所在的 C 盘）' : ''),
                  ),
                  h('div', { className: 'wn-hint wn-hint-dim' }, '优先级：插件 config > 环境变量 > 配置文件 > 内置默认'),
                ),
              ),
            ),

        h('div', { className: 'wn-foot' }, '只读：这个页面不会改知识库里的任何文件。'),
      )

      // 同一个页面的另一面：谁在什么时候问过这个库、问到没有。
      if (tab === 'calls') {
        return h(
          'div',
          {
            className: 'wn-root',
            role: 'tabpanel',
            id: 'wn-settings-tabpanel-calls',
            'aria-labelledby': 'wn-settings-tab-calls',
          },
          head,
          tabs,
          h(WikiCallsSection, { embedded: true }),
        )
      }
      return overview
    }

    /* ------------------------------ 检索面板 ------------------------------ */

    // 通道名要能直接读出来。分数的权重写在 title 里 —— 想核的时候能核，
    // 不想核的时候不占地方。
    var VIA_LABEL = { name: '页名', alias: '别名', tag: '标签', body: '正文', index: '摘要' }
    var VIA_HINT = {
      name: '页名全等 120 分，页名含该词 60 分',
      alias: '别名含该词 50 分',
      tag: '标签含该词 25 分',
      body: '正文每命中一次 3 分，最多算 12 次',
      index: '只在其它通道都是 0 时按 index 摘要给 8 分（只补漏，不抢位）',
    }

    /**
     * 把正文里命中查询词的地方标出来。
     *
     * 只做「标位置」，不改正文 —— 长词优先，否则「上下文工程」会被「上下文」切成两截。
     * 返回数组（字符串与 <mark> 混排），交给 React 转义，不拼 HTML 字符串。
     */
    function highlightNodes(text, terms) {
      var body = String(text === undefined || text === null ? '' : text)
      if (body === '') return body
      var words = []
      for (var i = 0; i < (Array.isArray(terms) ? terms.length : 0); i += 1) {
        var word = String(terms[i] === undefined || terms[i] === null ? '' : terms[i])
        if (word !== '' && words.indexOf(word) === -1) words.push(word)
      }
      if (words.length === 0) return body
      words.sort(function (a, b) {
        return b.length - a.length
      })
      var pattern = words
        .map(function (word) {
          return word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
        })
        .join('|')
      var re = new RegExp('(' + pattern + ')', 'gi')
      var out = []
      var last = 0
      var match = re.exec(body)
      var index = 0
      while (match !== null) {
        if (match.index > last) out.push(body.slice(last, match.index))
        out.push(h('mark', { key: 'mk' + index, className: 'wn-mark' }, match[0]))
        index += 1
        last = match.index + match[0].length
        if (match[0] === '') re.lastIndex += 1
        match = re.exec(body)
      }
      if (last < body.length) out.push(body.slice(last))
      return out
    }

    /**
     * 通用「复制」按钮：citation、查询词都用它 —— 复制逻辑只写一份。
     * 剪贴板不可用（http 下的老浏览器、或没有权限）时不假装成功文案骗人，
     * 但也别弹错：按钮保持原样，用户再点一次也不会更糟。
     */
    function CopyButton(props) {
      var text = String(props.text === undefined ? '' : props.text)
      var copiedTuple = useState(false)
      var copied = copiedTuple[0]
      var setCopied = copiedTuple[1]
      var unsupportedTuple = useState(false)
      var unsupported = unsupportedTuple[0]
      var setUnsupported = unsupportedTuple[1]
      function copy() {
        var clipboard = typeof navigator !== 'undefined' ? navigator.clipboard : undefined
        if (clipboard === undefined || clipboard === null || typeof clipboard.writeText !== 'function') {
          setUnsupported(true)
          return
        }
        setUnsupported(false)
        clipboard.writeText(text).then(
          function () {
            setCopied(true)
          },
          function () {},
        )
      }
      return h(
        'button',
        {
          className: props.className || 'wn-cite-copy',
          type: 'button',
          title: unsupported ? '当前环境不支持复制' : props.title || '复制',
          disabled: text === '',
          onClick: copy,
        },
        copied ? props.doneLabel || '已复制' : props.label || '复制',
      )
    }

    /** citation 那一行的「复制」：复制的是原文出处，方便贴进对话或别的地方核对。 */
    function CiteRow(props) {
      var text = String(props.text === undefined ? '' : props.text)
      return h(
        'div',
        { className: 'wn-hit-cite' },
        h('span', { className: 'wn-hit-cite-text' }, text),
        text === '' ? null : h(CopyButton, { text: text, title: '复制这行出处' }),
      )
    }

    function TermChip(props) {
      var term = props.term
      var parts = term.parts || []
      var detail =
        parts.length === 0
          ? '未命中'
          : parts
              .map(function (part) {
                var name = VIA_LABEL[part.via] || part.via
                return name + (part.via === 'body' ? ' ×' + part.count : '') + ' ' + part.score
              })
              .join(' · ')
      var hint =
        parts.length === 0
          ? '这个词在这页里一次都没出现'
          : parts.map(function (part) { return (VIA_HINT[part.via] || part.via) + ' → ' + part.score + ' 分' }).join('\n')
      return h(
        'span',
        {
          className: 'wn-chip' + (parts.length === 0 ? ' wn-chip-dim' : ''),
          title: hint,
        },
        h('span', { className: 'wn-chip-term' }, term.term),
        h('span', { className: 'wn-chip-detail' }, detail),
      )
    }

    function SearchHit(props) {
      var hit = props.hit
      var terms = Array.isArray(hit.termHits) ? hit.termHits : []
      var rank = typeof props.rank === 'number' ? props.rank : 1
      var top = typeof props.top === 'number' && props.top > 0 ? props.top : hit.score || 1
      var ratio = top > 0 ? (hit.score || 0) / top : 0
      // 太短的条看不见，但也不该假装它有分量：6% 只是让它视觉上存在。
      var width = Math.max(6, Math.min(100, Math.round(ratio * 100)))
      var termsText = terms.map(function (term) {
        return term.term
      })
      var open = props.open === true
      var detailsProps = { className: 'wn-hit' + (props.active === true ? ' wn-hit-active' : '') }
      // 键盘上下选中的那一条默认展开：不然「选中」只剩一道边框，看不出选了干嘛
      if (open) detailsProps.open = true
      return h(
        'details',
        detailsProps,
        h(
          'summary',
          { className: 'wn-hit-head' },
          // summary 当 flex 容器在部分浏览器里会被 UA 样式顶掉（它自带 display 规则），
          // 所以真正的行布局交给里面这层 span —— summary 只负责「可点、可展开」。
          h(
            'span',
            { className: 'wn-hit-row' },
            h('span', { className: 'wn-hit-rank' }, String(rank)),
          // 页名会被 ellipsis 截断，鼠标停上去要能看到全名
          h('span', { className: 'wn-hit-name', title: hit.name }, hit.name),
          hit.type !== '' && props.hideType !== true ? h('span', { className: 'wn-hit-type' }, hit.type) : null,
          hit.allTerms === false ? h('span', { className: 'wn-hit-partial' }, '部分词') : null,
          h(
            'span',
            { className: 'wn-hit-meter', 'aria-hidden': 'true' },
            h('span', { className: 'wn-hit-meter-fill', style: { width: width + '%' } }),
          ),
          h('span', { className: 'wn-hit-score' }, String(hit.score)),
          ),
        ),
        h(
          'div',
          { className: 'wn-hit-body' },
          h(
            'div',
            { className: 'wn-why' },
            terms.map(function (term) {
              return h(TermChip, { key: term.term, term: term })
            }),
          ),
          hit.section && hit.section.title !== ''
            ? (typeof hit.section.line === 'number' && hit.section.line > 0 && typeof hit.file === 'string' && typeof props.onOpenSection === 'function'
                // 节级锚点：能跳才渲染成按钮；line 缺失、无文件路径、或静态预览（没传回调）时退回纯文本，
                // 免得预览里出现一个按了没反应的假按钮。
                ? h(
                    'button',
                    {
                      type: 'button',
                      className: 'wn-hit-section wn-hit-section-link',
                      title: '在编辑器里打开「' + hit.section.title + '」（第 ' + hit.section.line + ' 行）',
                      onClick: function () {
                        props.onOpenSection(hit.file, hit.name, hit.section.line, hit.section.title)
                      },
                    },
                    '§ ' + hit.section.title + ' · L' + hit.section.line,
                  )
                : h('div', { className: 'wn-hit-section' }, '§ ' + hit.section.title))
            : null,
          h(
            'div',
            { className: 'wn-hit-text' },
            hit.section && hit.section.text !== ''
              ? highlightNodes(hit.section.text, termsText)
              : '（这一页命中了，但没有命中某个正文小节）',
          ),
          h(CiteRow, { text: hit.citation || '' }),
        ),
      )
    }

    /* -------------------- 面板里可复用的几块（预览也用它） -------------------- */

    /**
     * 按「类型」分桶。只在真有两种以上类型时才分组：单一类型加标题只是多一层噪音。
     * 纯函数，好测，也让预览不必再抄一遍分桶逻辑。
     */
    function groupHits(hits) {
      var groups = []
      for (var i = 0; i < hits.length; i += 1) {
        var name = hits[i].type === '' ? '未标类型' : hits[i].type
        var bucket = null
        for (var j = 0; j < groups.length; j += 1) {
          if (groups[j].name === name) bucket = groups[j]
        }
        if (bucket === null) {
          bucket = { name: name, items: [] }
          groups.push(bucket)
        }
        bucket.items.push({ hit: hits[i], rank: i + 1 })
      }
      return { groups: groups, grouped: groups.length > 1 }
    }

    /** 计数行：命中多少、参与打分多少、多快、库多大；OR 降级时多一句黄字。 */
    function CountRow(props) {
      var result = props.result
      var shown = Array.isArray(result.hits) ? result.hits.length : 0
      return h(
        'div',
        { className: 'wn-count' },
        h(
          'span',
          { className: 'wn-count-main' },
          '命中 ' + result.total + ' 页',
          // 条数被 limit 截住时说清楚，否则「命中 7 页」下面只列 3 条会让人以为漏了。
          shown < result.total ? '（显示前 ' + shown + '）' : '',
        ),
        result.orFallback === true
          ? h(
              'span',
              { className: 'wn-count-orfallback' },
              // 兜底有两条路：OR（命中任一）与字面覆盖率（v1.6 起的第三条路）。
              // 说错会让人以为自己看到的是「任一词命中」的结果，实际是整句都没命中。
              result.coverageFallback === true
                ? '没有一页命中整句，已按字面覆盖率匹配（≥45%）'
                : '没有一条命中全部词，已降级为「命中任一」',
            )
          : null,
        h(
          'span',
          { className: 'wn-count-meta' },
          '参与打分 ' +
            result.considered +
            ' 页 · ' +
            (result.elapsedMs || 0) +
            ' ms' +
            (typeof result.scanned === 'number' ? ' · 库 ' + result.scanned + ' 页' : ''),
        ),
      )
    }

    /** 查询诊断：这次真正参与打分的词、各自命中多少页、AND 还是 OR。 */
    function TermRow(props) {
      var terms = Array.isArray(props.termPages) ? props.termPages : []
      if (terms.length === 0) return null
      return h(
        'div',
        { className: 'wn-terms' },
        h('span', { className: 'wn-terms-label' }, '实际用的词'),
        terms.map(function (item) {
          var missed = (item.pages || 0) === 0
          return h(
            'span',
            {
              key: item.term,
              className: 'wn-term' + (missed ? ' wn-term-miss' : ''),
              title: missed ? '这个词在库里一页都没沾到 —— 换个说法或换个词' : '这个词在 ' + item.pages + ' 页上拿到了分',
            },
            h('span', { className: 'wn-term-word' }, item.term),
            h('span', { className: 'wn-term-count' }, missed ? '没沾到' : item.pages + ' 页'),
          )
        }),
        h(
          'span',
          { className: 'wn-terms-mode' },
          props.matchMode === 'or' ? '匹配：命中任一（OR）' : '匹配：全词都要（AND）',
        ),
      )
    }

    /**
     * 词表映射提示：把用户的大白话翻成了什么术语。suspicious 时额外提醒核对词表——
     * 这是「AI 全自动维护」的自保出口：只有本次明确没命中才叫人，平时不打扰。
     */
    function TranslationRow(props) {
      var tr = props.translation
      if (!tr || tr.applied !== true) return null
      return h(
        'div',
        { className: 'wn-translation' + (tr.suspicious === true ? ' wn-translation-warn' : ''), role: 'status' },
        h('span', null, '词表映射：'),
        h('span', { className: 'wn-translation-from' }, '「' + tr.from + '」'),
        h('span', null, ' → 按 '),
        h('span', { className: 'wn-translation-to' }, '「' + tr.to + '」'),
        h('span', null, ' 检索'),
        tr.suspicious === true
          ? h('span', { className: 'wn-translation-hint' }, '翻了仍没命中，这条映射可能写错或过期，请核对库根的 _词表.md')
          : null,
      )
    }

    /** 命中列表：分组与否、选中哪条、分数条按「相对第一名」缩放。 */
    function HitList(props) {
      var hits = Array.isArray(props.hits) ? props.hits : []
      if (hits.length === 0) return null
      var active = typeof props.active === 'number' ? props.active : -1
      var top = hits[0].score
      function node(item, hideType) {
        return h(SearchHit, {
          key: item.hit.name,
          hit: item.hit,
          rank: item.rank,
          top: top,
          hideType: hideType,
          active: active === item.rank - 1,
          open: active === item.rank - 1,
          onOpenSection: props.onOpenSection,
        })
      }
      var split = groupHits(hits)
      return h(
        'div',
        { className: 'wn-hit-list' },
        split.grouped
          ? split.groups.map(function (group) {
              return h(
                'div',
                { className: 'wn-group', key: group.name },
                h('div', { className: 'wn-group-label' }, group.name + '（' + group.items.length + '）'),
                group.items.map(function (item) {
                  return node(item, true)
                }),
              )
            })
          : hits.map(function (hit, index) {
              return node({ hit: hit, rank: index + 1 }, false)
            }),
      )
    }

    /** 空状态：库多大、覆盖到哪、以及几个能直接点的标签。 */
    function EmptyState(props) {
      var lib = props.lib
      var pick = typeof props.onPick === 'function' ? props.onPick : function () {}
      var unset = lib !== null && lib !== undefined && (lib.source === 'unset' || String(lib.root || '') === '')
      // 没配库时说「还没填路径」，不要说「库 0 页」：后者会被读成「你库里什么都没有」
      if (unset) {
        return h(
          'div',
          { className: 'wn-empty' },
          h('div', { className: 'wn-empty-line' }, '还没有配置知识库路径 —— 上面「当前库」那一栏填一个装了 .md 笔记的文件夹，或设置环境变量 DSH_WIKI_ROOT。'),
          h('div', { className: 'wn-empty-cov' }, '没配置时检索会直接报错，而不是返回空结果 —— 免得把「还没连上」读成「库里没有」。'),
        )
      }
      return h(
        'div',
        { className: 'wn-empty' },
        lib !== null && lib !== undefined
          ? h(
              'div',
              { className: 'wn-empty-lib' },
              // 「份资料」是错的：stats.resources 数的是资料页数。原件份数在每页的「来源数量」里。
              '库 ' + lib.pages + ' 页 · 资料页 ' + lib.resources + ' 个 · 实时同步：' + lib.watch,
            )
          : null,
        lib !== null && lib !== undefined
          ? h(
              'div',
              { className: 'wn-empty-cov' },
              '参与检索 ' +
                lib.pages +
                ' 页 / ' +
                lib.sections +
                ' 个小节' +
                (lib.oversized > 0 ? ' · 超大未读 ' + lib.oversized : '') +
                (lib.unreadable > 0 ? ' · 读不了 ' + lib.unreadable : '') +
                (lib.skipped > 0 ? ' · 跳过 ' + lib.skipped : ''),
            )
          : null,
        h('div', { className: 'wn-empty-line' }, '和模型调 wiki_recall 是同一条检索路径 —— 这儿查不到，模型也拿不到。'),
        lib !== null && lib !== undefined && Array.isArray(lib.topics) && lib.topics.length > 0
          ? h(
              'div',
              { className: 'wn-suggest' },
              h('span', { className: 'wn-suggest-label' }, '试试'),
              lib.topics.map(function (topic) {
                return h(
                  'button',
                  {
                    key: topic.tag,
                    className: 'wn-chip wn-suggest-chip',
                    type: 'button',
                    title: '库里 ' + topic.count + ' 个页面带这个标签',
                    onClick: function () {
                      pick(topic.tag)
                    },
                  },
                  h('span', { className: 'wn-chip-term' }, topic.tag),
                )
              }),
            )
          : null,
      )
    }

    /**
     * 检索面板：设置页与右侧栏共用同一个组件。
     *
     * 它只做一件事 —— 把人放进模型的位置：同一条 `/api/wiki-notes/search`，
     * 也就是同一个 run(mode:'search')。所以「面板上看到的」和「模型拿到的」不可能分叉。
     */
    function WikiSearchPanel(props) {
      var compact = props !== null && props !== undefined && props.compact === true
      // 从「探索 → 标签」点一个标签进来时，查询词由外面递：进来就带着它跑，
      // 别让人在检索框里再打一遍刚点的那个词。
      var seed = props !== null && props !== undefined && typeof props.seed === 'string' ? props.seed : ''
      var seedSeq = props !== null && props !== undefined && typeof props.seedSeq === 'number' ? props.seedSeq : 0

      var queryTuple = useState(seed)
      var query = queryTuple[0]
      var setQuery = queryTuple[1]

      var resultTuple = useState(null)
      var result = resultTuple[0]
      var setResult = resultTuple[1]

      var busyTuple = useState(false)
      var busy = busyTuple[0]
      var setBusy = busyTuple[1]

      var errorTuple = useState('')
      var error = errorTuple[0]
      var setError = errorTuple[1]
      // 点「§ 小节」跳行后的回执：和检索错误分开，别让成功提示也顶着红框和「重试」按钮。
      var openNoteTuple = useState('')
      var openNote = openNoteTuple[0]
      var setOpenNote = openNoteTuple[1]

      // 连按回车会发出多个请求；只认最后一次 —— 先发的慢响应不许盖掉后发的。
      var seqRef = useRef(0)
      // /open（点 § 小节跳行）这条链独立于 runSearch 的 seqRef，单独活一个开关：
      // 面板卸载后编辑器回调才回来时，别在死组件上 setOpenNote（评审 C1）。
      var openAliveRef = useRef(true)
      // 边打边查的防抖：停手 350ms 才发，不然每敲一个字就扫一遍库。
      var timerRef = useRef(0)
      var activeTuple = useState(-1)
      var active = activeTuple[0]
      var setActive = activeTuple[1]
      // 最近查过的词。只活在这一次会话里，不落盘 —— 这不是第二本账，
      // 是「刚查过的还热着」；写盘反而要处理清理、隐私、跨设备不一致。
      var historyTuple = useState([])
      var history = historyTuple[0]
      var setHistory = historyTuple[1]
      // 快捷键要把焦点送进输入框，只能靠 DOM 引用
      var inputRef = useRef(null)

      // 空状态得有点信息可看：库多大、同步开没开、库里的词长什么样。
      // 失败就算了 —— 建议是锦上添花，拿不到建议不该让面板看起来像坏了。
      var libTuple = useState(null)
      var lib = libTuple[0]
      var setLib = libTuple[1]
      useEffect(function () {
        var alive = true
        apiGet('/state', SCAN_TIMEOUT_MS)
          .then(function (data) {
            if (!alive || data === null || data === undefined) return
            var stats = data.stats || {}
            setLib({
              pages: stats.pages || 0,
              resources: stats.resources || 0,
              watch: data.watch === 'on' ? '开' : '关',
              topics: (Array.isArray(data.topics) ? data.topics : []).slice(0, 6),
              // 覆盖诊断：空结果时要说清「是库里没有，还是这次没读到」
              sections: stats.sections || 0,
              oversized: stats.oversized || 0,
              unreadable: stats.unreadable || 0,
              skipped: stats.skipped || 0,
              root: data.scannedRoot || data.root || '',
              // 没配库时 stats 全是 0，空状态会写成「库 0 页」—— 读起来像「库里什么都没有」，
              // 而实际是「还没填路径」。这两个字段用来分开这两种情况。
              source: typeof data.source === 'string' ? data.source : '',
              sourceLabel: typeof data.sourceLabel === 'string' ? data.sourceLabel : '',
            })
          })
          .catch(function () {})
        return function () {
          alive = false
          // 卸载时把还没发的防抖查询掐掉：不然 350ms 后回调会在已死组件上 setState。
          if (timerRef.current !== 0 && typeof clearTimeout === 'function') clearTimeout(timerRef.current)
          timerRef.current = 0
        }
      }, [])

      // 卸载时关掉 /open 的回调开关（runSearch 由 seqRef 作废，/state 由自己那个 alive 管，
      // 只有 /open 这条链原先没人管）。
      useEffect(function () {
        openAliveRef.current = true
        return function () { openAliveRef.current = false }
      }, [])

      // `/` 或 Ctrl/⌘+K 把焦点送进输入框：面板挂在侧栏时，手通常不在鼠标上。
      useEffect(function () {
        if (typeof window === 'undefined' || typeof window.addEventListener !== 'function') return undefined
        function onKey(event) {
          var target = event.target
          var tag = target !== null && target !== undefined && target.tagName ? String(target.tagName).toLowerCase() : ''
          if (tag === 'input' || tag === 'textarea') return
          var isSlash = event.key === '/' && event.metaKey !== true && event.ctrlKey !== true
          var isCombo = (event.metaKey === true || event.ctrlKey === true) && String(event.key).toLowerCase() === 'k'
          if (!isSlash && !isCombo) return
          var node = inputRef.current
          if (node === null || node === undefined || typeof node.focus !== 'function') return
          event.preventDefault()
          node.focus()
        }
        window.addEventListener('keydown', onKey)
        return function () {
          window.removeEventListener('keydown', onKey)
        }
      }, [])

      // 外面递进来的词换了（又点了一个标签）就再跑一次；同一个词点两次也算换 ——
      // seedSeq 是计数，不是词本身，所以这里不能拿文本比较。
      var seedRef = useRef(seedSeq)
      useEffect(
        function () {
          if (seed === '') return
          if (seedRef.current === seedSeq) return
          seedRef.current = seedSeq
          runSearch(seed)
        },
        [seed, seedSeq],
      )

      function runSearch(text) {
        var trimmed = String(text === undefined ? query : text).trim()
        // 不再因为 busy 就丢弃新查询：中文边打边查时，上一个请求还在飞、
        // 用户已经改完词了，丢掉新查询的结果就是「输入框写着 A，下面列的是 B 的结果」。
        // 先发的请求由 seqRef 作废，所以并发不会互相覆盖。
        if (trimmed === '') return
        setQuery(trimmed)
        setActive(-1)
        seqRef.current = seqRef.current + 1
        var seq = seqRef.current
        setBusy(true)
        setError('')
        // 和模型同样的默认条数（5 条），侧栏放宽到 8 条方便扫。
        apiGet('/search?q=' + encodeURIComponent(trimmed) + '&limit=' + (compact ? 8 : 5), SCAN_TIMEOUT_MS)
          .then(function (data) {
            if (seq !== seqRef.current) return
            setResult(data)
            // 记「查完了」而不是「开始查」：请求失败时不该留下一个装作查过的词。
            setHistory(function (previous) {
              var next = [trimmed]
              for (var i = 0; i < previous.length && next.length < SEARCH_HISTORY_MAX; i += 1) {
                if (previous[i] !== trimmed) next.push(previous[i])
              }
              return next
            })
          })
          .catch(function (failure) {
            if (seq !== seqRef.current) return
            setResult(null)
            setError(failure && failure.message ? failure.message : '查询失败')
          })
          .then(function () {
            if (seq !== seqRef.current) return
            setBusy(false)
          })
      }

      function submit() {
        // 手动提交要压掉待发的防抖请求，不然回车后还会再发一次同样的查询
        if (timerRef.current !== 0 && typeof clearTimeout === 'function') clearTimeout(timerRef.current)
        timerRef.current = 0
        runSearch(query)
      }

      function scheduleSearch(text) {
        if (typeof setTimeout !== 'function') return
        if (timerRef.current !== 0 && typeof clearTimeout === 'function') clearTimeout(timerRef.current)
        timerRef.current = setTimeout(function () {
          timerRef.current = 0
          var trimmed = String(text === undefined ? '' : text).trim()
          // 一个字就查多半是噪音：中文单字命中面太宽，结果没人看
          if (trimmed.length < 2) return
          runSearch(trimmed)
        }, 350)
      }

      function clearAll() {
        if (timerRef.current !== 0 && typeof clearTimeout === 'function') clearTimeout(timerRef.current)
        timerRef.current = 0
        seqRef.current = seqRef.current + 1
        setQuery('')
        setResult(null)
        setError('')
        setActive(-1)
      }

      // 命中卡里点「§ 小节 · L行」= 跳到源文件那一行。和下方「打开文件」共用一个动作，
      // 区别只是多带了 line/heading：后端据此拼编辑器 deep link，非法行号会自动退回开整篇。
      function openSection(file, name, line, heading) {
        setOpenNote('正在打开「' + heading + '」…')
        var payload = { path: file, line: line, heading: heading }
        apiPost('/open', payload, TIMEOUT_MS)
          .then(function (next) {
            if (!openAliveRef.current) return
            if (next !== null && typeof next === 'object' && next.ok === true) {
              // 主链接由服务端按本机已注册协议挑好（obsidian 优先、vscode 回退）；
              // 没有注册任何协议时，服务端仍开了文件本体，这里就不亮废链接。
              var primary = next.primary && typeof next.primary === 'object' ? next.primary : null
              var link = primary && primary.url ? primary.url : ''
              setOpenNote(
                link !== ''
                  ? '已在 ' + primary.label + ' 请求跳到「' + heading + '」第 ' + line + ' 行；没跳到可复制：' + link
                  : '已在编辑器打开「' + name + '」' + (line > 0 ? '（本机没检测到可跳行的编辑器）' : ''),
              )
              return
            }
            setOpenNote('打不开：' + ((next && next.error) || '未知错误'))
          })
          .catch(function (error) {
            if (!openAliveRef.current) return
            setOpenNote('打不开：' + error.message)
          })
      }

      var hits = result !== null && Array.isArray(result.hits) ? result.hits : []

      return h(
        'div',
        { className: 'wn-panel' + (compact ? ' wn-panel-compact' : '') },
        h(
          'div',
          { className: 'wn-search' },
          h('input', {
            className: 'wn-input wn-search-input',
            type: 'text',
            value: query,
            ref: inputRef,
            spellCheck: false,
            'aria-label': '检索词',
            placeholder: '输入关键词，例如「项目 复盘」',
            onChange: function (event) {
              var next = event.target.value
              setQuery(next)
              scheduleSearch(next)
            },
            onKeyDown: function (event) {
              // 中文输入法正在组词时，回车是「确认候选词」、Esc 是「取消候选」，都不是面板的动作。
              // 这里连 preventDefault 都不能做，否则会把 IME 自己的确认吃掉。
              var composing = event.isComposing === true || event.keyCode === 229
              if (composing) return
              if (event.key === 'Enter') {
                event.preventDefault()
                submit()
                return
              }
              if (event.key === 'Escape') {
                event.preventDefault()
                clearAll()
                return
              }
              // 上下键在结果之间走：面板里不该非拿鼠标不可
              if (event.key === 'ArrowDown' && hits.length > 0) {
                event.preventDefault()
                setActive(function (prev) {
                  return Math.min(prev + 1, hits.length - 1)
                })
                return
              }
              if (event.key === 'ArrowUp' && hits.length > 0) {
                event.preventDefault()
                setActive(function (prev) {
                  return Math.max(prev - 1, 0)
                })
              }
            },
          }),
          // 查一次常常要换个地方再查：把这次的词原样带走，比让人重新敲一遍强。
          query.trim() === ''
            ? null
            : h(CopyButton, {
                className: 'wn-copy-query',
                text: query.trim(),
                label: '复制词',
                title: '复制这次的查询词',
              }),
          h(
            'button',
            {
              className: 'wn-btn wn-btn-primary',
              type: 'button',
              disabled: busy || query.trim() === '',
              onClick: submit,
            },
            busy ? '查…' : '查一下',
          ),
        ),

        // 最近查过：一排词，点一下就重查。不复用 seed 那条通道 ——
        // 那是「别的窗递进来的词」，这是「我刚查过的词」，混在一起会互相覆盖。
        history.length === 0
          ? null
          : h(
              'div',
              { className: 'wn-history', role: 'group', 'aria-label': '最近查过' },
              h('span', { className: 'wn-history-label' }, '最近'),
              history.map(function (item) {
                return h(
                  'button',
                  {
                    type: 'button',
                    key: 'hist-' + item,
                    className: 'wn-btn wn-history-item',
                    title: '再查一次「' + item + '」',
                    onClick: function () {
                      runSearch(item)
                    },
                  },
                  item,
                )
              }),
            ),

        error !== ''
          ? h('div', { className: 'wn-notice wn-notice-err' },
              h('span', { className: 'wn-notice-mark' }, '!'),
              h('span', { className: 'wn-notice-text' }, error),
              h('button', { type: 'button', className: 'wn-btn', onClick: function () { runSearch(query) } }, '重试'),
            )
          : null,

        // 点小节跳行的回执：中性提示，不顶着红框、也不带「重试」。
        openNote !== '' && error === ''
          ? h('div', { className: 'wn-notice', role: 'status' }, h('span', { className: 'wn-notice-text' }, openNote))
          : null,

        busy
          ? h('div', { className: 'wn-busy', role: 'status', 'aria-live': 'polite' }, '检索中…')
          : null,

        // 结果行也报给读屏：没有 aria-live 时，「命中 3 页」这种变化只有看得见的人知道
        result !== null
          ? h('div', { role: 'status', 'aria-live': 'polite' }, h(CountRow, { result: result }))
          : null,

        result !== null ? h(TermRow, { termPages: result.termPages, matchMode: result.matchMode }) : null,

        result !== null ? h(TranslationRow, { translation: result.translation }) : null,

        result !== null && hits.length === 0
          ? h(Notice, {
              tone: 'warn',
              message: '一条也没命中。要么库里确实没写这个说法，要么该换个词 —— 中文不分词，写整句只会一个词都匹配不上。',
            })
          : null,

        // 零命中时把宿主算好的「最接近的几页」摆出来：0 命中在界面上和「库里没有这块」
        // 长得一模一样，这一栏是两者唯一的区别。它只在零命中时出现，永不混进命中列表。
        result !== null && hits.length === 0 && Array.isArray(result.nearMiss) && result.nearMiss.length > 0
          ? h(
              'div',
              { className: 'wn-near' },
              h('div', { className: 'wn-near-head' }, '最接近的 ' + result.nearMiss.length + ' 页'),
              result.nearMiss.map(function (item) {
                return h(
                  'button',
                  {
                    key: String(item.file || item.name),
                    type: 'button',
                    className: 'wn-near-row',
                    title:
                      item.filtered === true
                        ? '这一页被这次的过滤条件筛掉了 —— 放开筛选再搜一次'
                        : '按这一页的措辞再搜一遍',
                    onClick: function () {
                      runSearch(String(item.name))
                    },
                  },
                  h('span', { className: 'wn-near-name' }, String(item.name)),
                  h('span', { className: 'wn-near-cov' }, '沾边 ' + String(item.coverage) + '%'),
                  item.filtered === true ? h('span', { className: 'wn-near-tag' }, '被过滤') : null,
                )
              }),
              h('p', { className: 'wn-note' }, '这些只是字面最沾边，不等于它们回答了问题；点一条按它的措辞再搜一遍。'),
            )
          : null,

        h(HitList, { hits: hits, active: active, onOpenSection: openSection }),

        result === null && error === '' && busy === false ? h(EmptyState, { lib: lib, onPick: runSearch }) : null,
      )
    }

    /* -------------------------- 调用审计（第二页签） -------------------------- */

    /** 轮询间隔。2 秒够看清「模型刚刚查了没有」，又不至于把本机 HTTP 当心跳打。 */
    var CALLS_POLL_MS = 2000
    var CALLS_LIMIT = 200
    /** 检索窗留几个「最近查过」的词。8 个正好一排，再多就得换行，反而挡结果。 */
    var SEARCH_HISTORY_MAX = 8
    /** 一页几条。10 条是「一眼扫完、不用滚」的量，再多就该靠筛选而不是靠滚动。 */
    var CALLS_PAGE_SIZE = 10

    function callsSourceLabel(source) {
      return source === 'panel' ? '面板' : '模型'
    }

    /** 把 setState 的结果合并进旧对象：stub 环境里 setter 是空函数，这里也不依赖它。 */
    function patchState(prev, patch) {
      var next = {}
      Object.keys(prev).forEach(function (key) {
        next[key] = prev[key]
      })
      Object.keys(patch).forEach(function (key) {
        next[key] = patch[key]
      })
      return next
    }

    /** 指标为 null 时不许伪装成 0%；「没有数据」和「0 次违规」必须是两种状态。 */
    function governancePercent(metric) {
      if (!metric || typeof metric.value !== 'number' || !Number.isFinite(metric.value)) return '没有数据'
      return (metric.value * 100).toFixed(1) + '%'
    }

    /** 每项指标都带分子分母、有效样本数、排除数与排除原因，不许只报一个百分比。 */
    function governanceDetail(metric) {
      if (!metric) return ''
      function shown(value) {
        return value === null || value === undefined ? '—' : String(value)
      }
      var parts = [
        '分子/分母：' + shown(metric.numerator) + '/' + shown(metric.denominator),
        '有效样本：' + shown(metric.effective_samples),
        '排除：' + shown(metric.excluded_count),
      ]
      var reasons = Array.isArray(metric.exclude_reasons) ? metric.exclude_reasons : []
      if (reasons.length > 0) parts.push('排除原因：' + reasons.join('、'))
      return parts.join(' · ')
    }

    function governanceMetricRow(label, metric, extraClassName) {
      var text = governancePercent(metric)
      if (label === '有效 Verify 违规发现率' && metric && metric.numerator === 0
        && typeof metric.denominator === 'number' && metric.denominator > 0) {
        text = '0 次违规（0.0%）'
      }
      var sample = metric && typeof metric.effective_samples === 'number' ? metric.effective_samples : null
      var small = sample === null || sample < 10
      var hint = sample === null ? '样本很少，仅供参考' : '样本仅 ' + sample + ' 条，仅供参考'
      return h(
        'div',
        { className: 'wn-gov-row' + (extraClassName ? ' ' + extraClassName : '') },
        h('div', { className: 'wn-gov-row-head' }, h('span', null, label), h('b', null, text)),
        h('div', { className: 'wn-gov-detail' }, governanceDetail(metric)),
        small ? h('div', { className: 'wn-gov-sample' }, hint) : null,
      )
    }

    /** 治理指标面板只挂在「知识库 → 调用记录」页签内，不另开页签或一级入口。 */
    function WikiGovernancePanel(props) {
      var g = props && props.governance
      var head = h('div', { className: 'wn-gov-head' }, '记录与治理（插件侧两本账，与 Python 观察日志分开）')
      var on = !!(g && g.observe_enabled === true && g.state !== 'disabled' && g.state !== 'unavailable')
      var offHint = '记录开关未启用，因此没有数据'
      if (!on) {
        return h(
          'div',
          { className: 'wn-gov' },
          head,
          h('div', { className: 'wn-gov-off' }, (g && g.message) || offHint),
          h('div', { className: 'wn-gov-note' }, '记录与治理是否启用：未启用 · 窗口 ' + String((g && g.window && g.window.days) || 7) + ' 天'),
          h('div', { className: 'wn-gov-note' }, '断言数量：数据不可用'),
          h('div', { className: 'wn-gov-note' }, '观察到的核验链收敛率：' + offHint),
        )
      }

      var metrics = g.metrics || {}
      var trigger = metrics.required_check_verification_trigger_rate
      var discovery = metrics.effective_verify_violation_discovery_rate
      var coverage = metrics.observation_coverage
      var rows = [
        governanceMetricRow('必核项 Context 核验触发率', trigger),
        governanceMetricRow('有效 Verify 违规发现率', discovery),
        governanceMetricRow('观察覆盖率', coverage),
      ]
      var group = trigger && trigger.groups && trigger.groups.partial_insufficient
      if (group) {
        rows.push(governanceMetricRow('其中 partial / insufficient 分组', group, 'wn-gov-sub'))
      }

      var conv = g.convergence || {}
      var convParts = []
      if (typeof conv.converged === 'number') convParts.push('已收敛 ' + conv.converged)
      if (typeof conv.unresolved === 'number') convParts.push('仍未收敛 ' + conv.unresolved)
      if (typeof conv.not_rechecked === 'number') convParts.push('未复核 ' + conv.not_rechecked)

      var ex = g.excluded || {}
      var cs = ex.context_samples || {}
      var vc = ex.verify_calls || {}
      var exParts = []
      ;['restart_not_observed', 'capacity'].forEach(function (key) {
        if (typeof cs[key] === 'number' && cs[key] > 0) exParts.push('样本 ' + key + ' ' + cs[key])
      })
      ;['context_missing', 'context_expired', 'context_corrupt', 'exec_failed'].forEach(function (key) {
        if (typeof vc[key] === 'number' && vc[key] > 0) exParts.push('Verify ' + key + ' ' + vc[key])
      })
      if (typeof ex.late_verify === 'number' && ex.late_verify > 0) exParts.push('迟到 Verify ' + ex.late_verify)

      return h(
        'div',
        { className: 'wn-gov' },
        head,
        h('div', { className: 'wn-gov-note' }, '记录与治理是否启用：已启用 · 窗口 ' + String((g.window && g.window.days) || 7) + ' 天'),
        h('div', { className: 'wn-gov-rows' }, rows),
        h('div', { className: 'wn-gov-note' }, '断言数量：数据不可用'),
        h('div', { className: 'wn-gov-note' }, '观察到的核验链收敛率：' + (convParts.length > 0 ? convParts.join(' / ') : '没有数据')),
        h('div', { className: 'wn-gov-note' }, exParts.length > 0 ? '排除：' + exParts.join(' · ') : '排除：无'),
        h('div', { className: 'wn-gov-note' }, '收敛只表示观察到的核验链，不等于最终回答已证明可靠。'),
      )
    }

    /**
     * Context↔Verify 链配对：把一次 wiki_context 和它后续的逐轮 wiki_verify 绑成一对并排显示。
     * 只看治理账本里的白名单元数据（支持度、必核项数、违规族、第几轮收敛），不碰引文/页面路径，
     * 也不破 Python 网关 v1 的字段白名单。挂「调用记录」页签内、治理指标面板之后。
     */
    function WikiPairPanel() {
      var stateTuple = useState({ pairs: [], error: '', loading: true })
      var state = stateTuple[0]
      var setState = stateTuple[1]
      var aliveRef = useRef(true)

      var load = useCallback(function () {
        return apiGet('/governance/pairs?limit=20').then(
          function (data) {
            if (aliveRef.current !== true) return
            setState({
              pairs: Array.isArray(data && data.pairs) ? data.pairs : [],
              error: '',
              loading: false,
            })
          },
          function (error) {
            if (aliveRef.current !== true) return
            setState(function (prev) {
              return patchState(prev, { loading: false, error: String((error && error.message) || error) })
            })
          },
        )
      }, [])

      useEffect(function () {
        aliveRef.current = true
        load()
        var timer = setInterval(function () {
          if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return
          load()
        }, CALLS_POLL_MS)
        return function () {
          aliveRef.current = false
          clearInterval(timer)
        }
      }, [load])

      function supportLabel(support) {
        if (support === 'sufficient') return '够用（有原文依据）'
        if (support === 'partial') return '不全（只有摘要）'
        if (support === 'insufficient') return '不够（缺关键证据）'
        if (support === 'weak_only') return '只有弱证据'
        return support || '不清楚'
      }

      function statusLabel(status) {
        if (status === 'ok') return '✅ 通过，没问题'
        if (status === 'violations_found') return '❌ 没通过'
        if (status === 'context_missing') return '查不到当时的资料（不可用）'
        if (status === 'context_expired') return '资料过期（不可用）'
        if (status === 'context_corrupt') return '资料损坏（不可用）'
        return status || '不清楚'
      }

      // 违规族翻成人话；同类多条合并成「×N」，不再重复刷屏。
      function violationLabel(t) {
        if (t === 'fabricated_quote') return '把摘要当原文引用'
        if (t === 'conditional_limit_missing') return '没说清适用条件'
        if (t === 'unsupported_numeric_claim') return '数字没依据'
        if (t === 'gap_not_disclosed') return '隐瞒资料缺口'
        if (t === 'duplicate_as_independent') return '把重复来源当成多个证据'
        if (t === 'review_flag_missing') return '没标出需要复核'
        return t
      }

      function formatViolations(types) {
        var counts = {}
        for (var i = 0; i < types.length; i++) {
          var label = violationLabel(types[i])
          counts[label] = (counts[label] || 0) + 1
        }
        return Object.keys(counts)
          .map(function (label) {
            return counts[label] > 1 ? label + ' ×' + counts[label] : label
          })
          .join('、')
      }

      function statusClass(status) {
        if (status === 'ok') return 'wn-pair-ok'
        if (status === 'violations_found') return 'wn-pair-bad'
        return 'wn-pair-warn'
      }

      var head = h('div', { className: 'wn-pair-head' }, '问答批改记录')
      var note = h(
        'div',
        { className: 'wn-gov-note' },
        '这里只记录先查库再下结论的问答，并且要开启记录开关才会记。',
      )

      if (state.loading) return h('div', { className: 'wn-pair' }, head, note, h('div', { className: 'wn-gov-note' }, '读取中…'))
      if (state.error !== '') return h('div', { className: 'wn-pair' }, head, note, h('div', { className: 'wn-calls-warn' }, '读不到记录：' + state.error))
      if (state.pairs.length === 0) {
        return h(
          'div',
          { className: 'wn-pair' },
          head,
          note,
          h('div', { className: 'wn-gov-note' }, '还没有批改记录。开启记录开关后，先查库再下结论的问答才会记在这里。'),
        )
      }

      var cards = state.pairs.map(function (pair) {
        var rounds = Array.isArray(pair.verify_rounds) ? pair.verify_rounds : []
        var roundRows = rounds.length === 0
          ? [h('div', { className: 'wn-pair-round' }, h('span', { className: 'wn-pair-warn' }, '还没查过'))]
          : rounds.map(function (r) {
              var types = Array.isArray(r.violation_types) ? r.violation_types : []
              var extra = r.unusable_reason ? ' · ' + r.unusable_reason : ''
              return h(
                'div',
                { className: 'wn-pair-round', key: String(r.attempt_seq) + '-' + String(r.ts) },
                h('span', { className: 'wn-pair-round-no' }, '第 ' + String(r.attempt_seq) + ' 次'),
                h('span', { className: statusClass(r.status) }, statusLabel(r.status)),
                types.length > 0 ? h('span', { className: 'wn-pair-types' }, '问题：' + formatViolations(types)) : null,
                extra ? h('span', { className: 'wn-gov-note' }, extra) : null,
              )
            })

        return h(
          'div',
          { className: 'wn-pair-card', key: pair.context_id },
          h(
            'div',
            { className: 'wn-pair-left' },
            h('div', { className: 'wn-pair-label' }, '① 当时的情况'),
            h('div', { className: 'wn-pair-id', title: pair.context_id }, '记录编号：' + pair.context_id + '（回查用）'),
            h('div', { className: 'wn-pair-line' }, '资料情况：' + supportLabel(pair.support)),
            h('div', { className: 'wn-pair-line' }, '要核对的点：' + String(pair.required_check_count) + ' 条'),
          ),
          h(
            'div',
            { className: 'wn-pair-right' },
            h(
              'div',
              { className: 'wn-pair-right-head' },
              h('div', { className: 'wn-pair-label' }, '② 检查结果（查了 ' + String(rounds.length) + ' 次）'),
              pair.converged === true
                ? h('span', { className: 'wn-pair-ok' }, '✅ 改对了')
                : h('span', { className: 'wn-pair-warn' }, '还没改对'),
            ),
            h('div', { className: 'wn-pair-rounds' }, roundRows),
          ),
        )
      })

      return h(
        'div',
        { className: 'wn-pair' },
        head,
        note,
        h('div', { className: 'wn-pair-list' }, cards),
      )
    }

    /**
     * 「知识库 · 调用」。
     *
     * 存在的理由：wiki_observe 只看网关那三次调用，wiki_recall 压根不写观察日志。
     * 所以「模型到底查没查库」这件事，之前只能去翻会话转录。这个页面就是那本账。
     */
    function WikiCallsSection(props) {
      var stateTuple = useState({ rows: [], totals: null, enabled: true, window: 0, governance: null, error: '', errorStatus: 0, loading: true })
      var state = stateTuple[0]
      var setState = stateTuple[1]

      var filterTuple = useState('all')
      var filter = filterTuple[0]
      var setFilter = filterTuple[1]

      var missTuple = useState(false)
      var onlyMiss = missTuple[0]
      var setOnlyMiss = missTuple[1]

      // 账本是流水，页码也是流水式的：翻页只切当前这一屏，不重新请求。
      // 一次最多 200 条已经在手里了，切页再去问服务端只是多一次往返。
      var pageTuple = useState(0)
      var page = pageTuple[0]
      var setPage = pageTuple[1]

      // 清空要按两次：第一次只把按钮变成「确认清空？」，4 秒内不确认就复原。
      // 不用 window.confirm —— 系统对话框在自己页面里显得突兀，也不好统一风格。
      var confirmClearTuple = useState(false)
      var confirmClear = confirmClearTuple[0]
      var setConfirmClear = confirmClearTuple[1]
      var confirmTimerRef = useRef(null)

      // 写操作飞行中给按钮一个看得见的忙态。busyRef 只防重入、不触发重渲，
      // 所以用 state 显示「处理中…」并禁用控件。
      var actionBusyTuple = useState('')
      var actionBusy = actionBusyTuple[0]
      var setActionBusy = actionBusyTuple[1]

      // 切走页面后别再 setState：轮询还在跑，往已卸载的组件写 state 只会刷警告。
      var aliveRef = useRef(true)
      // 同一时刻只发一个写请求，别让轮询和手点清空撞在一起。
      var busyRef = useRef('')

      var load = useCallback(
        function () {
          var path = '/calls?limit=' + CALLS_LIMIT
          if (filter !== 'all') path = path + '&source=' + filter
          if (onlyMiss) path = path + '&only=miss'
          return apiGet(path).then(
            function (data) {
              if (aliveRef.current !== true) return
              setState({
                rows: Array.isArray(data && data.rows) ? data.rows : [],
                totals: (data && data.totals) || null,
                enabled: !(data && data.enabled === false),
                window: data && typeof data.window === 'number' ? data.window : 0,
                governance: data && data.governance && typeof data.governance === 'object' ? data.governance : null,
                error: '',
                errorStatus: 0,
                loading: false,
              })
            },
            function (error) {
              if (aliveRef.current !== true) return
              setState(function (prev) {
                return patchState(prev, { loading: false, error: String((error && error.message) || error), errorStatus: (error && error.status) || 0 })
              })
            },
          )
        },
        [filter, onlyMiss],
      )

      // 换筛选条件就会换一批行：留在第 5 页只会看到一片空白，页码归零。
      useEffect(
        function () {
          setPage(0)
        },
        [filter, onlyMiss],
      )

      useEffect(
        function () {
          aliveRef.current = true
          load()
          var timer = setInterval(function () {
            // 页面在后台时跳过：没人看，白花一次请求。
            if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return
            load()
          }, CALLS_POLL_MS)
          return function () {
            aliveRef.current = false
            clearInterval(timer)
            if (confirmTimerRef.current !== null) {
              clearTimeout(confirmTimerRef.current)
              confirmTimerRef.current = null
            }
          }
        },
        [load],
      )

      function runAction(path, body, label) {
        if (busyRef.current !== '') return
        busyRef.current = label
        setActionBusy(label)
        apiPost(path, body || {}).then(
          function () {
            busyRef.current = ''
            setActionBusy('')
            load()
          },
          function (error) {
            busyRef.current = ''
            setActionBusy('')
            setState(function (prev) {
              return patchState(prev, { error: String((error && error.message) || error) })
            })
          },
        )
      }

      function clearCalls() {
        if (confirmClear !== true) {
          setConfirmClear(true)
          if (confirmTimerRef.current !== null) clearTimeout(confirmTimerRef.current)
          confirmTimerRef.current = setTimeout(function () {
            confirmTimerRef.current = null
            setConfirmClear(false)
          }, 4000)
          return
        }
        if (confirmTimerRef.current !== null) {
          clearTimeout(confirmTimerRef.current)
          confirmTimerRef.current = null
        }
        setConfirmClear(false)
        runAction('/calls/clear', {}, 'clear')
      }

      function toggleEnabled() {
        runAction('/calls/config', { enabled: state.enabled !== true }, 'toggle')
      }

      var totals = state.totals || {}
      var hitRate = typeof totals.hitRate === 'number' ? Math.round(totals.hitRate * 100) + '%' : '—'

      var filterButtons = [
        ['all', '全部'],
        ['model', '模型'],
        ['panel', '面板'],
      ].map(function (item) {
        return h(
          'button',
          {
            key: item[0],
            type: 'button',
            className: filter === item[0] ? 'wn-btn wn-btn-on' : 'wn-btn',
            'aria-pressed': filter === item[0],
            onClick: function () {
              setFilter(item[0])
            },
          },
          item[1],
        )
      })

      var allRows = state.rows || []
      var dayOf = function (row) {
        return typeof row.ts === 'string' ? row.ts.slice(0, 10) : ''
      }
      // 只把「需要注意」的状态挑出来：ok 是常态，铺一列绿字只会让异常更难被发现。
      // 兜底优先于 status：一次 or / 字面兜底命中，status 仍然是 ok，但结果的可信度已经降了一档。
      var badgeOf = function (row) {
        var fallback = typeof row.fallback === 'string' ? row.fallback : ''
        if (fallback === 'coverage') return { text: '字面兜底', warn: true }
        if (fallback === 'or') return { text: '放宽 OR', warn: false }
        var status = typeof row.status === 'string' ? row.status : ''
        if (status === '' || status === 'ok') return null
        return { text: status, warn: status !== 'partial' }
      }

      var rows = allRows.map(function (row, index) {
        var slow = typeof row.ms === 'number' && row.ms > 1000
        // 日期只在跨天的那一行加深：同一天里重复 10 次日期只是噪声，
        // 但整列都不写日期，翻到第二页就分不清「昨天」和「刚才」。
        var day = dayOf(row)
        var dayIsNew = index === 0 || dayOf(allRows[index - 1]) !== day
        var badge = badgeOf(row)
        var scannedHint = row.considered === null || row.considered === undefined
          ? ''
          : '参与 ' + String(row.considered) + ' 页'
        var scoreHint = row.topScore === null || row.topScore === undefined ? '' : '最高 ' + String(row.topScore) + ' 分'
        var hints = [scannedHint, scoreHint].filter(function (part) { return part !== '' }).join(' · ')
        return h(
          'tr',
          { key: String(row.ts) + '-' + String(index) },
          h(
            'td',
            { className: 'wn-calls-time' },
            h('span', { className: dayIsNew ? 'wn-calls-day wn-calls-day-new' : 'wn-calls-day' }, day === '' ? '—' : day.slice(5)),
            h('span', { className: 'wn-calls-clock' }, typeof row.ts === 'string' ? row.ts.slice(11, 16) : ''),
          ),
          h('td', null, callsSourceLabel(row.source)),
          h('td', null, row.tool === '' || row.tool === undefined ? '—' : row.tool),
          h('td', null, row.mode === '' || row.mode === undefined ? '—' : row.mode),
          h(
            'td',
            { className: 'wn-calls-query', title: typeof row.query === 'string' ? row.query : '' },
            row.query === '' || row.query === undefined ? '（无查询词）' : row.query,
          ),
          h(
            'td',
            { className: 'wn-calls-hits', title: hints },
            row.hits === null || row.hits === undefined ? '—' : String(row.hits),
          ),
          h(
            'td',
            { className: 'wn-calls-considered' },
            row.considered === null || row.considered === undefined ? '—' : String(row.considered),
          ),
          h(
            'td',
            { className: 'wn-calls-score', title: '原始分非百分比' },
            row.topScore === null || row.topScore === undefined ? '—' : String(row.topScore),
          ),
          h('td', { className: slow ? 'wn-calls-ms wn-slow' : 'wn-calls-ms' }, typeof row.ms === 'number' ? row.ms + 'ms' : '—'),
          h(
            'td',
            { className: 'wn-calls-diag' },
            badge === null
              ? '—'
              : h('span', { className: badge.warn ? 'wn-badge wn-badge-warn' : 'wn-badge' }, badge.text),
          ),
          h('td', { className: row.ok === false ? 'wn-calls-ms wn-slow' : 'wn-calls-ms' }, row.ok === false ? '失败' : row.ok === true ? '成功' : '—'),
        )
      })

      // 反复打空的查询：同一句话查了三次还是 0，比「今天零命中 6 次」有用得多 ——
      // 前者指向「该换词」，后者只说明「今天运气不好」。
      var missGroups = (function () {
        var map = new Map()
        allRows.forEach(function (row) {
          if (row.hits !== 0) return
          var key = typeof row.query === 'string' ? row.query.trim().toLowerCase() : ''
          if (key === '') key = '（无查询词）'
          var item = map.get(key) || { query: key, count: 0, last: '' }
          item.count += 1
          if (typeof row.ts === 'string' && row.ts > item.last) item.last = row.ts
          map.set(key, item)
        })
        var out = []
        map.forEach(function (item) { out.push(item) })
        out.sort(function (a, b) {
          return b.count - a.count || (a.query < b.query ? -1 : a.query > b.query ? 1 : 0)
        })
        return out
      })()

      // 一页 10 条：账本是流水，200 行铺开只会把「今天查了什么」埋在中间。
      // 切页只在本地切片，不再发请求 —— 全部行本来就在这一屏手里。
      var totalRows = rows.length
      var totalPages = Math.max(1, Math.ceil(totalRows / CALLS_PAGE_SIZE))
      // 轮询会整批换行：页码可能已经越界，夹住它，而不是让列表凭空变空。
      var safePage = Math.min(Math.max(page, 0), totalPages - 1)
      var pageStart = safePage * CALLS_PAGE_SIZE
      var pageRows = rows.slice(pageStart, pageStart + CALLS_PAGE_SIZE)

      var pager =
        totalRows <= CALLS_PAGE_SIZE
          ? null
          : h(
              'div',
              { className: 'wn-pager', role: 'group', 'aria-label': '调用记录分页' },
              h(
                'button',
                {
                  type: 'button',
                  className: 'wn-btn',
                  disabled: safePage === 0,
                  onClick: function () {
                    setPage(safePage - 1)
                  },
                },
                '上一页',
              ),
              h(
                'span',
                { className: 'wn-pager-info' },
                '第 ' +
                  String(pageStart + 1) +
                  '–' +
                  String(Math.min(pageStart + CALLS_PAGE_SIZE, totalRows)) +
                  ' 条 · 共 ' +
                  String(totalRows) +
                  ' 条 · 第 ' +
                  String(safePage + 1) +
                  '/' +
                  String(totalPages) +
                  ' 页',
              ),
              h(
                'button',
                {
                  type: 'button',
                  className: 'wn-btn',
                  disabled: safePage >= totalPages - 1,
                  onClick: function () {
                    setPage(safePage + 1)
                  },
                },
                '下一页',
              ),
            )

      var body =
        rows.length === 0
          ? h('div', { className: 'wn-calls-empty' }, '还没有调用记录。让模型查一次库，或者在「检索」页签里自己查一次 —— 两条路都记进同一个账本。')
          : h(
              'table',
              { className: 'wn-calls-table' },
              h(
                'thead',
                null,
                h(
                  'tr',
                  null,
                  h('th', null, '时间'),
                  h('th', null, '来源'),
                  h('th', null, '工具'),
                  h('th', null, '模式'),
                  h('th', null, '问题'),
                  h('th', null, '命中'),
                  h('th', null, '参与页'),
                  h('th', { title: '原始分非百分比' }, '最高分'),
                  h('th', null, '耗时'),
                  h('th', null, '诊断'),
                  h('th', null, '成败'),
                ),
              ),
              h('tbody', null, pageRows),
            )

      // 一屏十条 + 翻页脚：表格和翻页脚是一体的，别让 pager 漂到别处。
      if (pager !== null) body = h('div', { className: 'wn-calls-body' }, body, pager)

      var embedded = props !== null && props !== undefined && props.embedded === true

      return h(
        'div',
        // 嵌进「知识库」页时不再套一层 .wn-root —— 那会把间距和 padding 叠加两遍。
        { className: embedded === true ? 'wn-calls' : 'wn-root wn-calls' },
        // 标题与页签由外层给，这里不重复一个头。
        embedded === true
          ? null
          : h(
              'div',
              { className: 'wn-head' },
              h('div', { className: 'wn-title' }, '调用记录'),
              h(
                'div',
                { className: 'wn-sub' },
                '模型和面板每一次查库都记在这儿。这是唯一能回答「我这句问话，它到底查了没有」的地方。',
              ),
            ),
        h(
          'div',
          { className: 'wn-calls-stats' },
          h('div', { className: 'wn-calls-stat' }, h('b', null, String(totals.calls === undefined ? 0 : totals.calls)), h('span', null, '今日调用')),
          h('div', { className: 'wn-calls-stat' }, h('b', null, hitRate), h('span', null, '命中率')),
          h('div', { className: 'wn-calls-stat' }, h('b', null, String(totals.misses === undefined ? 0 : totals.misses)), h('span', null, '零命中')),
        ),
        h(
          'div',
          { className: 'wn-calls-note' },
          '统计基于最近 ' + String(state.window === undefined ? 0 : state.window) + ' 条记录；命中率分母不含 verify / observe。',
        ),
        missGroups.length === 0
          ? null
          : h(
              'div',
              { className: 'wn-card wn-miss-card' },
              h(
                'div',
                { className: 'wn-card-head' },
                h('span', { className: 'wn-card-title' }, '反复打空的查询'),
                h('span', { className: 'wn-badge wn-badge-warn' }, String(missGroups.length) + ' 句'),
              ),
              h('div', { className: 'wn-dim' }, '同一句话反复查还是 0 命中，多半是库里的说法和这句对不上 —— 换词比再查一次有用。'),
              h(
                'div',
                { className: 'wn-miss-list' },
                missGroups.slice(0, 5).map(function (item) {
                  return h(
                    'div',
                    { className: 'wn-miss-row', key: item.query },
                    h('span', { className: 'wn-miss-count' }, '×' + String(item.count)),
                    h('span', { className: 'wn-miss-query', title: item.query }, item.query),
                    h('span', { className: 'wn-miss-when' }, item.last === '' ? '' : item.last.slice(5, 16)),
                  )
                }),
              ),
            ),
        h(WikiGovernancePanel, { governance: state.governance }),
        h(WikiPairPanel),
        h(
          'div',
          { className: 'wn-calls-bar' },
          filterButtons,
          h(
            'label',
            { className: 'wn-calls-check' },
            h('input', {
              type: 'checkbox',
              checked: onlyMiss === true,
              onChange: function () {
                setOnlyMiss(onlyMiss !== true)
              },
            }),
            '只看零命中',
          ),
          h(
            'label',
            { className: 'wn-calls-check' },
            h('input', {
              type: 'checkbox',
              checked: state.enabled === true,
              disabled: actionBusy !== '',
              onChange: toggleEnabled,
            }),
            '记录开关',
          ),
          h('span', { className: 'wn-calls-warn' }, '记录开关同时控制检索调用记录与治理观察；关闭会清空现有记录与待核验状态，期间指标不可用'),
          h(
            'button',
            {
              type: 'button',
              className: confirmClear === true ? 'wn-btn wn-btn-danger' : 'wn-btn',
              disabled: actionBusy !== '' || confirmClear !== true,
              onClick: clearCalls,
            },
            actionBusy !== '' ? '处理中…' : confirmClear === true ? '确认清空？不可撤销' : '清空',
          ),
        ),
        state.error === '' || state.error === undefined
          ? null
          : h('div', { className: 'wn-notice wn-notice-err' },
              h('span', { className: 'wn-notice-mark' }, '!'),
              h('span', { className: 'wn-notice-text' }, callsErrorHint(state.errorStatus), state.error),
              h('button', { type: 'button', className: 'wn-btn', onClick: load }, '重试'),
            ),
        body,
        h('div', { className: 'wn-foot' }, '账本只记这 13 个字段：时间、来源、工具、模式、问题、命中、耗时、成败，外加状态、兜底方式、参与页数、告警数、最高分。页面路径与正文一律不进。'),
      )
    }

    /* ------------------------------ 样式 ------------------------------ */

    var CSS = [
      '.wn-root{',
      '--wn-fg:var(--dsw-alias-label-primary);',
      '--wn-muted:var(--dsw-alias-label-secondary);',
      '--wn-faint:var(--dsw-alias-label-tertiary,var(--dsw-alias-label-dimmed));',
      '--wn-card:var(--dsw-alias-bg-layer-1);',
      '--wn-bar:var(--dsw-alias-bg-layer-2);',
      '--wn-field:var(--dsw-alias-bg-layer-3,var(--dsw-alias-bg-layer-2));',
      '--wn-line:var(--dsw-alias-border-l2);',
      '--wn-line-soft:var(--dsw-alias-border-l1);',
      '--wn-brand:var(--dsw-alias-brand-primary,var(--dsw-alias-button-primary-fill));',
      '--wn-brand-fg:var(--dsw-alias-label-primary-foreground);',
      '--wn-ok:var(--dsw-alias-state-success-primary);',
      '--wn-warn:var(--dsw-alias-state-warn-primary);',
      '--wn-err:var(--dsw-alias-state-error-primary);',
      "font-family:var(--dsw-font-family-sans,var(--dsw-font-family,-apple-system,BlinkMacSystemFont,\"Segoe UI\",\"PingFang SC\",\"Microsoft YaHei\",sans-serif));",
      'color:var(--wn-fg);display:flex;flex-direction:column;gap:14px;padding:2px;box-sizing:border-box;max-width:100%;}',
      '.wn-title{font-size:15px;font-weight:650;letter-spacing:.2px;}',
      '.wn-sub{font-size:12.5px;color:var(--wn-muted);margin-top:5px;line-height:1.6;}',
      '.wn-dim{font-size:12.5px;color:var(--wn-muted);}',
      '.wn-stats{display:flex;gap:10px;flex-wrap:wrap;}',
      '.wn-stat{flex:1 1 96px;min-width:96px;background:var(--wn-bar);border:1px solid var(--wn-line-soft);border-radius:10px;padding:10px 12px;}',
      '.wn-stat-value{font-size:22px;font-weight:600;line-height:1.15;font-variant-numeric:tabular-nums;}',
      '.wn-stat-label{font-size:11.5px;color:var(--wn-muted);margin-top:3px;}',
      '.wn-stat-warn .wn-stat-value{color:var(--wn-warn);}',
      '.wn-scale{font-size:12px;color:var(--wn-muted);}',
      '.wn-cov{display:flex;flex-wrap:wrap;gap:5px 12px;font-size:11.5px;color:var(--wn-muted);font-variant-numeric:tabular-nums;}',
      '.wn-cov-item{white-space:nowrap;}',
      '.wn-cov-warn{color:var(--wn-warn);}',
      '.wn-cov-path{flex:1 1 100%;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11px;}',
      '.wn-card{background:var(--wn-card);border:1px solid var(--wn-line);border-radius:12px;padding:13px 14px;display:flex;flex-direction:column;gap:10px;}',
      '.wn-card-head{display:flex;align-items:center;gap:8px;}',
      '.wn-card-title{font-size:12.5px;font-weight:600;color:var(--wn-muted);}',
      '.wn-badge{font-size:11px;padding:2px 7px;border-radius:999px;border:1px solid var(--wn-line);color:var(--wn-muted);background:var(--wn-bar);white-space:nowrap;}',
      '.wn-badge-ok{color:var(--wn-ok);border-color:color-mix(in srgb,var(--wn-ok) 35%,transparent);}',
      '.wn-badge-warn{color:var(--wn-warn);border-color:color-mix(in srgb,var(--wn-warn) 35%,transparent);}',
      '.wn-badge-muted{color:var(--wn-muted);}',
      '.wn-path{word-break:break-all;font-family:var(--dsw-font-family-mono,ui-monospace,SFMono-Regular,Menlo,Consolas,monospace);font-size:12px;background:var(--wn-field);border:1px solid var(--wn-line-soft);border-radius:8px;padding:8px 10px;}',
      '.wn-field-row{display:flex;gap:8px;}',
      '.wn-input{flex:1 1 auto;min-width:0;box-sizing:border-box;font-size:12.5px;font-family:var(--dsw-font-family-mono,ui-monospace,SFMono-Regular,Menlo,Consolas,monospace);color:var(--wn-fg);background:var(--wn-field);border:1px solid var(--wn-line);border-radius:8px;padding:8px 10px;outline:none;}',
      '.wn-input:focus{border-color:var(--wn-brand);box-shadow:0 0 0 3px color-mix(in srgb,var(--wn-brand) 18%,transparent);}',
      '.wn-actions{display:flex;gap:8px;flex-wrap:wrap;}',
      '.wn-probe-box{display:flex;flex-direction:column;gap:8px;}',
      '.wn-loading{display:flex;align-items:center;gap:10px;}',
      '.wn-btn{font-size:12.5px;padding:7px 13px;border-radius:8px;border:1px solid var(--wn-line);background:var(--wn-bar);color:var(--wn-fg);cursor:pointer;white-space:nowrap;}',
      '.wn-btn:hover:not(:disabled){filter:brightness(.97);}',
      '.wn-btn:disabled{opacity:.5;cursor:default;}',
      '.wn-btn:focus-visible,.wn-input:focus-visible{outline:2px solid var(--wn-brand);outline-offset:2px;}',
      '.wn-btn-primary{background:var(--wn-brand);color:var(--wn-brand-fg);border-color:transparent;}',
      '.wn-btn-ghost{background:transparent;color:var(--wn-muted);}',
      // 筛选按钮的选中态：以前只有类名没有规则，点「全部/模型/面板」看不出当前是哪一个
      '.wn-btn.wn-btn-on{color:var(--wn-brand);border-color:var(--wn-brand);font-weight:600;}',
      '.wn-btn-danger{color:var(--wn-err);border-color:color-mix(in srgb,var(--wn-err) 45%,transparent);background:color-mix(in srgb,var(--wn-err) 8%,transparent);}',
      '.wn-notice{font-size:12.5px;line-height:1.55;padding:8px 11px;border-radius:8px;border:1px solid var(--wn-line-soft);background:var(--wn-bar);color:var(--wn-muted);}',
      '.wn-notice-ok{color:var(--wn-ok);border-color:color-mix(in srgb,var(--wn-ok) 30%,transparent);background:color-mix(in srgb,var(--wn-ok) 8%,transparent);}',
      '.wn-notice-err{color:var(--wn-err);border-color:color-mix(in srgb,var(--wn-err) 30%,transparent);background:color-mix(in srgb,var(--wn-err) 8%,transparent);}',
      '.wn-notice-warn{color:var(--wn-warn);border-color:color-mix(in srgb,var(--wn-warn) 30%,transparent);background:color-mix(in srgb,var(--wn-warn) 8%,transparent);}',
      '.wn-probe{font-size:12px;color:var(--wn-muted);line-height:1.6;}',
      '.wn-hint{font-size:11.5px;color:var(--wn-muted);line-height:1.65;word-break:break-all;}',
      '.wn-prompt{display:flex;flex-direction:column;gap:7px;border-top:1px dashed var(--wn-line-soft);padding-top:11px;}',
      '.wn-prompt-head{display:flex;align-items:center;gap:7px;font-size:12.5px;color:var(--wn-fg);cursor:pointer;}',
      '.wn-textarea{font:inherit;font-size:12.5px;line-height:1.6;padding:8px 10px;border-radius:8px;border:1px solid var(--wn-line);background:var(--wn-bar);color:var(--wn-fg);resize:vertical;}',
      '.wn-textarea:focus-visible{outline:2px solid var(--wn-brand);outline-offset:2px;}',
      '.wn-textarea:disabled{opacity:.5;}',
      '.wn-preview-label{font-size:11.5px;color:var(--wn-muted);}',
      '.wn-preview{margin:0;font-size:11.5px;line-height:1.6;white-space:pre-wrap;word-break:break-word;padding:8px 10px;border-radius:8px;background:var(--wn-bar);border:1px solid var(--wn-line-soft);color:var(--wn-muted);max-height:180px;overflow:auto;}',
      '.wn-hint-warn{color:var(--wn-warn);}',
      '.wn-hint-dim{opacity:.75;}',
      '.wn-head{display:flex;flex-direction:column;gap:3px;}',
      '.wn-statusbar{display:flex;align-items:center;gap:7px;flex-wrap:wrap;font-size:11.5px;color:var(--wn-muted);}',
      '.wn-dot{width:7px;height:7px;border-radius:50%;flex:0 0 auto;}',
      '.wn-dot-on{background:var(--wn-ok);box-shadow:0 0 0 3px color-mix(in srgb,var(--wn-ok) 16%,transparent);}',
      '.wn-dot-off{background:var(--wn-faint);opacity:.5;}',
      '.wn-card-empty{border-style:dashed;}',
      '.wn-steps{display:flex;flex-direction:column;gap:7px;margin:2px 0;}',
      '.wn-step{display:flex;gap:8px;align-items:flex-start;font-size:12.5px;line-height:1.6;color:var(--wn-muted);}',
      '.wn-step-n{flex:0 0 auto;width:17px;height:17px;border-radius:50%;background:var(--wn-bar);border:1px solid var(--wn-line);color:var(--wn-muted);font-size:11px;line-height:15px;text-align:center;font-weight:600;}',
      '.wn-chips{display:flex;gap:6px;flex-wrap:wrap;}',
      '.wn-topics{display:flex;flex-direction:column;gap:6px;}',
      '.wn-topics-label{font-size:11.5px;color:var(--wn-muted);}',
      '.wn-toggle{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;font-size:11.5px;color:var(--wn-muted);cursor:pointer;}',
      '.wn-toggle input{cursor:pointer;}',
      '.wn-chip{display:inline-flex;align-items:baseline;gap:6px;font-size:11.5px;padding:2px 8px;border-radius:6px;background:var(--wn-bar);border:1px solid var(--wn-line-soft);color:var(--wn-muted);}',
      '.wn-chip-term{font-weight:600;color:var(--wn-fg);}',
      '.wn-chip-detail{color:var(--wn-muted);font-variant-numeric:tabular-nums;}',
      '.wn-chip-warn{color:var(--wn-warn);border-color:color-mix(in srgb,var(--wn-warn) 35%,transparent);}',
      '.wn-chip-dim{opacity:.7;}',
      '.wn-chip-dim .wn-chip-term{font-weight:500;color:var(--wn-muted);}',
      '.wn-actions-spacer{flex:1 1 auto;}',
      '.wn-details{border-top:1px solid var(--wn-line-soft);padding-top:9px;margin-top:2px;}',
      '.wn-details summary{font-size:11.5px;color:var(--wn-muted);cursor:pointer;user-select:none;list-style:none;}',
      '.wn-details summary::-webkit-details-marker{display:none;}',
      '.wn-details summary::before{content:"▸ ";color:var(--wn-faint);}',
      '.wn-details[open] summary::before{content:"▾ ";}',
      '.wn-details-body{display:flex;flex-direction:column;gap:4px;padding-top:8px;}',
      '.wn-panel{display:flex;flex-direction:column;gap:10px;}',
      '.wn-search{display:flex;gap:8px;align-items:center;}',
      '.wn-search-input{flex:1 1 auto;min-width:0;font-family:inherit;font-size:13px;}',
      // 计数行：主信息在左，元信息推到行尾 —— 一眼看到「命中几页」，想核再看耗时。
      '.wn-count{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;font-size:12px;color:var(--wn-muted);font-variant-numeric:tabular-nums;}',
      '.wn-count-main{color:var(--wn-fg);font-weight:600;}',
      '.wn-count-orfallback{font-size:11.5px;color:var(--wn-warn);}',
      '.wn-near{display:flex;flex-direction:column;gap:6px;padding:14px 16px;border:1px solid var(--dsw-alias-border-l1);border-radius:2px;background:var(--dsw-alias-bg-layer-1);}',
      '.wn-near-head{font-size:11px;font-weight:400;letter-spacing:0.12em;color:var(--dsw-alias-label-secondary);}',
      '.wn-near-row{display:flex;align-items:center;gap:10px;width:100%;font:inherit;text-align:left;padding:6px 0;border:0;border-bottom:1px solid var(--dsw-alias-border-l1);background:transparent;color:var(--dsw-alias-label-primary);cursor:pointer;transition:color 700ms ease-in-out;}',
      '.wn-near-row:hover{color:var(--dsw-alias-state-success-primary);}',
      '.wn-near-name{flex:1 1 auto;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
      '.wn-near-cov{flex:0 0 auto;font-size:11.5px;color:var(--dsw-alias-label-secondary);font-variant-numeric:tabular-nums;}',
      '.wn-near-tag{flex:0 0 auto;font-size:11px;color:var(--wn-warn);}',
      '.wn-history{display:flex;align-items:center;gap:6px;flex-wrap:wrap;}',
      '.wn-history-label{font-size:11px;color:var(--wn-muted);letter-spacing:0.08em;}',
      '.wn-history-item{max-width:220px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
      '.wn-count-meta{margin-left:auto;font-size:11px;color:var(--wn-muted);}',
      // 结果按行排、不按卡片：一列的边框会把 1/2/3 名的强弱比较打断。
      '.wn-hit-list{display:flex;flex-direction:column;border-top:1px solid var(--wn-line-soft);}',
      '.wn-hit{border-bottom:1px solid var(--wn-line-soft);}',
      '.wn-hit[open]{background:var(--wn-bar);}',
      '.wn-hit-head{display:block;padding:0;cursor:pointer;list-style:none;user-select:none;}',
      '.wn-hit-head::-webkit-details-marker{display:none;}',
      '.wn-hit-row{display:flex;align-items:center;gap:9px;padding:9px 5px;font-size:13px;line-height:1.45;}',
      '.wn-hit-row:hover{background:var(--wn-bar);}',
      '.wn-hit[open] .wn-hit-row:hover{background:transparent;}',
      '.wn-hit-rank{flex:0 0 15px;text-align:right;font-size:11px;color:var(--wn-muted);font-variant-numeric:tabular-nums;}',
      '.wn-hit-name{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:600;color:var(--wn-fg);}',
      '.wn-hit-type{font-size:10.5px;line-height:1.6;padding:0 5px;border-radius:5px;border:1px solid var(--wn-line-soft);color:var(--wn-muted);white-space:nowrap;}',
      '.wn-hit-partial{font-size:10.5px;color:var(--wn-warn);white-space:nowrap;}',
      '.wn-hit-meter{flex:0 0 44px;height:3px;border-radius:2px;margin-left:auto;background:var(--wn-line-soft);overflow:hidden;}',
      '.wn-hit-meter-fill{display:block;height:100%;border-radius:2px;background:color-mix(in srgb,var(--wn-brand) 58%,transparent);}',
      '.wn-hit-score{flex:0 0 32px;text-align:right;font-size:12.5px;font-weight:600;font-variant-numeric:tabular-nums;color:var(--wn-fg);}',
      '.wn-hit-body{display:flex;flex-direction:column;gap:7px;padding:2px 5px 12px 24px;}',
      '.wn-why{display:flex;flex-wrap:wrap;gap:5px;}',
      '.wn-hit-section{font-size:11px;color:var(--wn-muted);}',
      // 小节跳转 chip：看着像链接、点得到；不抢 summary 的展开行为。
      '.wn-hit-section-link{display:inline-block;background:none;border:0;padding:0;cursor:pointer;color:var(--wn-accent,var(--wn-muted));text-decoration:underline dotted;text-underline-offset:2px;}',
      '.wn-hit-section-link:hover{text-decoration-style:solid;}',
      // 设置页正文不设高度上限（页面本来就长，截断反而多出滚动条）；侧栏才封顶。
      '.wn-hit-text{font-size:12.5px;line-height:1.75;color:var(--wn-fg);white-space:pre-wrap;overflow-wrap:anywhere;padding-right:4px;}',
      '.wn-hit-cite{font-size:10.5px;color:var(--wn-muted);word-break:break-all;display:flex;align-items:baseline;gap:8px;}',
      '.wn-hit-cite-text{flex:1 1 auto;min-width:0;}',
      '.wn-cite-copy{flex:0 0 auto;font-family:inherit;font-size:10.5px;line-height:1.6;padding:0 6px;border-radius:5px;border:1px solid var(--wn-line);background:var(--wn-bar);color:var(--wn-muted);cursor:pointer;}',
      '.wn-cite-copy:hover{background:var(--wn-field);color:var(--wn-fg);}',
      '.wn-copy-query{flex:0 0 auto;font-family:inherit;font-size:12px;line-height:1.9;padding:0 9px;border-radius:7px;border:1px solid var(--wn-line);background:transparent;color:var(--wn-muted);cursor:pointer;}',
      '.wn-copy-query:hover{background:var(--wn-bar);color:var(--wn-fg);}',
      // 键盘走一圈时要看得见落点：录不录用户无所谓，不能靠鼠标才知道焦点在哪。
      '.wn-cite-copy:focus-visible,.wn-copy-query:focus-visible,.wn-suggest-chip:focus-visible,.wn-hit-head:focus-visible,.wn-search-input:focus-visible,.wn-btn:focus-visible{outline:2px solid var(--wn-brand);outline-offset:1px;}',
      '.wn-cite-copy:disabled,.wn-copy-query:disabled{opacity:.55;cursor:default;}',
      '.wn-cite-copy:hover{color:var(--wn-fg);border-color:var(--wn-line);}',
      // 正文里的命中位置：底纹而不是改字色，正文照旧可读
      '.wn-mark{background:color-mix(in srgb,var(--wn-warn) 22%,transparent);color:inherit;border-radius:2px;padding:0 1px;}',
      '.wn-hit-active{background:var(--wn-bar);}',
      // 查询诊断：引擎到底拿哪几个词去找的
      '.wn-terms{display:flex;flex-wrap:wrap;align-items:center;gap:6px;font-size:11.5px;color:var(--wn-muted);}',
      '.wn-terms-label{color:var(--wn-muted);}',
      '.wn-term{display:inline-flex;align-items:baseline;gap:5px;padding:1px 6px;border-radius:5px;border:1px solid var(--wn-line-soft);background:var(--wn-bar);}',
      '.wn-term-word{font-weight:600;color:var(--wn-fg);}',
      '.wn-term-count{font-variant-numeric:tabular-nums;color:var(--wn-muted);}',
      '.wn-term-miss{border-style:dashed;border-color:var(--wn-err);}',
      '.wn-term-miss .wn-term-word{color:var(--wn-err);}',
      '.wn-terms-mode{margin-left:auto;font-size:11px;color:var(--wn-muted);}',
      '.wn-translation{display:flex;flex-wrap:wrap;gap:4px;align-items:baseline;font-size:11.5px;color:var(--wn-muted);margin:4px 0;}',
      '.wn-translation-from{color:var(--wn-fg);}',
      '.wn-translation-to{color:var(--wn-accent, var(--dsw-alias-state-success-primary));font-weight:600;}',
      '.wn-translation-hint{flex-basis:100%;color:var(--dsw-alias-state-error-primary);font-size:11px;}',
      '.wn-group{display:flex;flex-direction:column;}',
      '.wn-group-label{font-size:10.5px;letter-spacing:.4px;color:var(--wn-muted);padding:9px 2px 3px;}',
      '.wn-busy{font-size:11.5px;color:var(--wn-muted);}',
      '.wn-empty-cov{font-size:11px;color:var(--wn-muted);font-variant-numeric:tabular-nums;line-height:1.6;}',
      '.wn-panel-compact .wn-hit-text{max-height:220px;overflow:auto;}',
      '.wn-panel-compact .wn-hit-row{padding:8px 2px;}',
      '.wn-panel-compact .wn-hit-body{padding-left:24px;padding-right:2px;}',
      // 空状态：与其留一片白，不如把「库多大」和「库里的词长什么样」摆出来。
      '.wn-empty{display:flex;flex-direction:column;gap:8px;padding:12px 13px;border:1px dashed var(--wn-line);border-radius:10px;}',
      '.wn-empty-lib{font-size:11.5px;color:var(--wn-muted);font-variant-numeric:tabular-nums;}',
      '.wn-empty-line{font-size:12px;line-height:1.6;color:var(--wn-muted);}',
      '.wn-suggest{display:flex;flex-wrap:wrap;align-items:center;gap:6px;}',
      '.wn-suggest-label{font-size:11px;color:var(--wn-muted);}',
      '.wn-suggest-chip{font-family:inherit;cursor:pointer;}',
      '.wn-suggest-chip:hover{border-color:var(--wn-brand);}',
      '.wn-suggest-chip:focus-visible{outline:2px solid var(--wn-brand);outline-offset:2px;}',
      '.wn-notice{display:flex;gap:7px;align-items:flex-start;}',
      '.wn-notice-mark{flex:0 0 auto;font-weight:700;opacity:.85;}',
      '.wn-notice-text{flex:1 1 auto;}',
      '.wn-foot{font-size:11.5px;color:var(--wn-muted);border-top:1px solid var(--wn-line-soft);padding-top:10px;}',
      '.wn-tabs{display:flex;gap:4px;border-bottom:1px solid var(--wn-line);padding-bottom:0;}',
      '.wn-tab{appearance:none;border:0;background:transparent;padding:7px 12px;font-size:12.5px;color:var(--wn-muted);cursor:pointer;border-bottom:2px solid transparent;margin-bottom:-1px;}',
      '.wn-tab:hover{color:var(--wn-fg);}',
      // 页签不是 .wn-btn，得单独给焦点环：否则用 Tab 键走过去时「当前焦点在哪」完全看不见
      '.wn-tab:focus-visible{outline:2px solid var(--wn-brand);outline-offset:2px;}',
      '.wn-tab-on{color:var(--wn-fg);font-weight:600;border-bottom-color:var(--wn-brand);}',
      // 左侧栏点开的那一整页：比设置页宽松，正文不封顶；页面自己滚，
      // 这样宿主给不给滚动容器都不会被裁掉半截。
      '.wn-page{height:100%;overflow:auto;padding:20px 22px 34px;gap:16px;max-width:1000px;margin:0 auto;width:100%;}',
      '.wn-page .wn-hit-text{max-height:none;}',
      '.wn-kv{display:flex;gap:10px;align-items:baseline;font-size:12.5px;line-height:1.7;}',
      '.wn-kv-key{flex:0 0 auto;min-width:78px;color:var(--wn-muted);}',
      '.wn-kv-value{flex:1 1 auto;min-width:0;overflow-wrap:anywhere;}',
      '.wn-mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;}',
      '.wn-actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center;}',
      // 标题与「打开知识库页」同一行：那条跳转是次要动作，不该单独占一行。
      '.wn-head-row{display:flex;align-items:center;gap:10px;}',
      '.wn-head-action{margin-left:auto;}',
      // 圆点表示「现在怎么样」。只靠文字写「正常」的话，扫一眼看不出来。
      '.wn-dot{width:7px;height:7px;border-radius:50%;flex:0 0 auto;background:var(--wn-faint);}',
      '.wn-dot-ok{background:var(--wn-ok);}',
      '.wn-dot-warn{background:var(--wn-warn);}',
      '.wn-dot-err{background:var(--wn-err);}',
      '.wn-calls-stats{display:flex;gap:10px;flex-wrap:wrap;}',
      '.wn-calls-stat{flex:1 1 120px;display:flex;flex-direction:column;gap:2px;padding:10px 12px;background:var(--wn-card);border:1px solid var(--wn-line-soft);border-radius:10px;}',
      '.wn-calls-stat b{font-size:20px;line-height:1.1;}',
      '.wn-calls-stat span{font-size:11.5px;color:var(--wn-muted);}',
      '.wn-calls-note{font-size:11.5px;color:var(--wn-muted);}',
      '.wn-calls-bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;}',
      '.wn-calls-check{display:inline-flex;gap:5px;align-items:center;font-size:12px;color:var(--wn-muted);}',
      '.wn-calls-table{width:100%;border-collapse:collapse;font-size:12px;}',
      '.wn-calls-table th{text-align:left;font-weight:600;color:var(--wn-muted);border-bottom:1px solid var(--wn-line);padding:6px 8px;}',
      '.wn-calls-table td{border-bottom:1px solid var(--wn-line-soft);padding:6px 8px;vertical-align:top;}',
      '.wn-calls-time{color:var(--wn-muted);white-space:nowrap;display:flex;flex-direction:column;gap:1px;line-height:1.25;}',
      '.wn-calls-day{font-size:10.5px;color:var(--wn-faint);font-variant-numeric:tabular-nums;}',
      '.wn-calls-day-new{color:var(--wn-fg);font-weight:600;}',
      '.wn-calls-clock{font-variant-numeric:tabular-nums;}',
      '.wn-calls-diag{white-space:nowrap;}',
      '.wn-miss-card{gap:8px;}',
      '.wn-miss-list{display:flex;flex-direction:column;gap:4px;}',
      '.wn-miss-row{display:flex;align-items:baseline;gap:8px;font-size:12px;}',
      '.wn-miss-count{flex:0 0 auto;color:var(--wn-warn);font-variant-numeric:tabular-nums;}',
      '.wn-miss-query{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
      '.wn-miss-when{flex:0 0 auto;color:var(--wn-faint);font-size:11px;font-variant-numeric:tabular-nums;}',
      '.wn-calls-query{max-width:320px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
      '.wn-calls-hits{text-align:right;font-variant-numeric:tabular-nums;}',
      '.wn-calls-considered,.wn-calls-score{text-align:right;font-variant-numeric:tabular-nums;color:var(--wn-muted);}',
      '.wn-calls-score{white-space:nowrap;}',
      '.wn-calls-ms{text-align:right;font-variant-numeric:tabular-nums;color:var(--wn-muted);}',
      '.wn-calls-ms.wn-slow{color:var(--dsw-alias-state-warn-primary);}',
      '.wn-calls-empty{padding:18px 12px;text-align:center;color:var(--wn-muted);font-size:12.5px;background:var(--wn-card);border:1px dashed var(--wn-line);border-radius:10px;}',
      '.wn-calls-warn{font-size:11.5px;color:var(--wn-warn);}',
      '.wn-calls-body{display:flex;flex-direction:column;gap:8px;}',
      '.wn-pager{display:flex;gap:8px;align-items:center;flex-wrap:wrap;}',
      '.wn-pager-info{font-size:11.5px;color:var(--wn-muted);font-variant-numeric:tabular-nums;}',
      '.wn-gov{display:flex;flex-direction:column;gap:7px;padding:12px;background:var(--wn-card);border:1px solid var(--wn-line-soft);border-radius:10px;}',
      '.wn-gov-head{font-size:12.5px;font-weight:600;color:var(--wn-fg);}',
      '.wn-gov-off{padding:8px 10px;background:var(--wn-bar);border-radius:8px;font-size:12px;color:var(--wn-muted);}',
      '.wn-gov-rows{display:flex;flex-direction:column;gap:6px;}',
      '.wn-gov-row{display:flex;flex-direction:column;gap:2px;padding:8px 10px;background:var(--wn-field);border:1px solid var(--wn-line-soft);border-radius:8px;}',
      // 分组行靠内缩表达层级，但**不能缩外框**：margin-left 会把右边那条边也推走，
      // 于是这一行的数字和上面三行右对齐就断了。缩内边距，外框宽度不动。
      '.wn-gov-row.wn-gov-sub{margin-left:0;padding-left:26px;background:transparent;border-style:dashed;}',
      '.wn-gov-row-head{display:flex;justify-content:space-between;gap:10px;font-size:12.5px;}',
      '.wn-gov-row-head b{font-variant-numeric:tabular-nums;}',
      '.wn-gov-detail,.wn-gov-note{font-size:11.5px;color:var(--wn-muted);line-height:1.5;}',
      // 小样本提示用警告色，别让「样本仅 N 条」混进正文被当成确定结论。
      '.wn-gov-sample{font-size:11px;color:var(--wn-warn);line-height:1.5;}',
      // tab 面板本体：min-width:0 防止里面的长表格把网格撑破。
      '.wn-tabpanel{min-width:0;}',
      // Context↔Verify 配对视图：左证据、右判定并排；账本不存引文，只显示元数据链。
      '.wn-pair{display:flex;flex-direction:column;gap:8px;padding:12px;background:var(--wn-card);border:1px solid var(--wn-line-soft);border-radius:10px;}',
      '.wn-pair-head{font-size:12.5px;font-weight:600;color:var(--wn-fg);}',
      '.wn-pair-list{display:flex;flex-direction:column;gap:8px;}',
      '.wn-pair-card{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.2fr);gap:10px;padding:10px;background:var(--wn-field);border:1px solid var(--wn-line-soft);border-radius:8px;}',
      '.wn-pair-left,.wn-pair-right{display:flex;flex-direction:column;gap:4px;min-width:0;}',
      '.wn-pair-right{border-left:1px solid var(--wn-line);padding-left:10px;}',
      '.wn-pair-label{font-size:11px;font-weight:600;color:var(--wn-muted);letter-spacing:0.02em;}',
      '.wn-pair-id,.wn-pair-observe{font-size:11px;color:var(--wn-faint);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-variant-numeric:tabular-nums;}',
      '.wn-pair-line{font-size:12px;color:var(--wn-fg);}',
      '.wn-pair-right-head{display:flex;align-items:baseline;justify-content:space-between;gap:8px;}',
      '.wn-pair-rounds{display:flex;flex-direction:column;gap:5px;}',
      '.wn-pair-round{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px;font-size:12px;}',
      '.wn-pair-round-no{color:var(--wn-muted);font-variant-numeric:tabular-nums;flex:0 0 auto;}',
      '.wn-pair-types{color:var(--wn-muted);font-size:11.5px;}',
      '.wn-pair-ok{color:var(--wn-ok);}',
      '.wn-pair-bad{color:var(--wn-err);font-weight:600;}',
      '.wn-pair-warn{color:var(--wn-warn);}',
      '}',
      '.hx{gap:0;max-width:1040px;margin:0 auto;width:100%;font-family:Inter,"Segoe UI",system-ui,-apple-system,sans-serif;font-weight:300;line-height:1.8;color:var(--dsw-alias-label-primary);}',
      '.hx *{box-sizing:border-box;}',
      '.hx-sec{margin:56px 0 0;}',
      '.hx-sec-head{display:flex;align-items:baseline;gap:16px;margin:0 0 24px;}',
      '.hx-h{margin:0;font-size:20px;font-weight:300;letter-spacing:0.04em;color:var(--dsw-alias-label-primary);}',
      '.hx-sec-note{font-size:12px;font-weight:400;letter-spacing:0.12em;color:var(--dsw-alias-label-secondary);}',
      '.hx-card{background:var(--dsw-alias-bg-layer-1);border:1px solid var(--dsw-alias-border-l1);border-radius:2px;padding:28px;transition:border-color 700ms ease-in-out,background-color 700ms ease-in-out;}',
      '.hx-card:hover{border-color:var(--dsw-alias-state-success-primary);}',
      '.hx-card-lead{padding:40px;}',
      '.hx-pad{padding:24px 28px;}',
      '.hx-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:16px;}',
      '.hx-grid-2{grid-template-columns:repeat(auto-fit,minmax(260px,1fr));}',
      '.hx-grid-3{grid-template-columns:repeat(auto-fit,minmax(190px,1fr));}',
      // 输入框与「打开」按钮在 1.8.3 跟页面窗一起删掉了，关系窗的「页面关联」又需要它们：
      // 同一个视觉语言重新长回来，仍是 2px 直角 + 700ms 过渡，不另起一套。
      '.hx-input{font:inherit;font-size:13px;line-height:1.6;color:var(--dsw-alias-label-primary);background:var(--dsw-alias-bg-layer-1);border:1px solid var(--dsw-alias-border-l1);border-radius:2px;padding:7px 10px;transition:border-color 700ms ease-in-out;}',
      '.hx-input:focus{outline:none;border-color:var(--dsw-alias-state-success-primary);}',
      '.hx-input::placeholder{color:var(--dsw-alias-label-tertiary);}',
      '.hx-bad{color:var(--dsw-alias-state-error-primary);}',
      '.hx-row-act{font:inherit;font-size:11px;letter-spacing:0.08em;color:var(--dsw-alias-brand-primary);background:transparent;border:1px solid var(--dsw-alias-border-l1);border-radius:2px;padding:2px 8px;cursor:pointer;transition:border-color 700ms ease-in-out,color 700ms ease-in-out;}',
      '.hx-row-act:hover{border-color:var(--dsw-alias-state-success-primary);color:var(--dsw-alias-state-success-primary);}',
      '.hx-co-row{align-items:center;}',
      '.hx-co-head{font:inherit;font-size:13px;color:var(--dsw-alias-label-primary);background:transparent;border:0;padding:0;min-width:96px;text-align:left;cursor:pointer;transition:color 700ms ease-in-out;}',
      '.hx-co-head:hover{color:var(--dsw-alias-state-success-primary);}',
      '.hx-co-list{display:flex;flex-wrap:wrap;gap:6px;justify-content:flex-end;}',
      '.hx-chip-sm{font-size:11px;padding:2px 8px;}',
      '.hx-link-bar{display:flex;gap:8px;align-items:center;margin-bottom:14px;}',
      '.hx-link-input{flex:1 1 auto;min-width:0;}',
      '.hx-link-col{display:flex;flex-direction:column;gap:8px;}',
      '.hx-link-row{display:flex;align-items:center;gap:8px;border-bottom:1px solid var(--dsw-alias-border-l1);padding:4px 0;}',
      '.hx-link-name{font:inherit;font-size:13px;color:var(--dsw-alias-label-primary);background:transparent;border:0;padding:0;flex:1 1 auto;text-align:left;cursor:pointer;transition:color 700ms ease-in-out;}',
      '.hx-link-name:hover{color:var(--dsw-alias-state-success-primary);}',
      '.hx-pane{display:flex;flex-direction:column;gap:16px;}',
      '.hx-label{font-size:11px;font-weight:400;letter-spacing:0.12em;color:var(--dsw-alias-label-secondary);margin:0 0 8px;}',
      '.hx-value{font-size:32px;font-weight:200;line-height:1.2;letter-spacing:-0.01em;color:var(--dsw-alias-label-primary);font-variant-numeric:tabular-nums;}',
      '.hx-note{margin:8px 0 0;font-size:12px;font-weight:300;line-height:1.8;color:var(--dsw-alias-label-secondary);}',
      '.hx-empty{margin:14px 0 0;}',
      '.hx-prompt{display:block;margin:10px 0 0;padding:12px 14px;border:1px solid var(--dsw-alias-border-l1);border-radius:2px;background:var(--dsw-alias-bg-layer-2);font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;line-height:1.7;color:var(--dsw-alias-label-primary);word-break:break-all;}',
      '.hx-actions-row{display:flex;gap:10px;flex-wrap:wrap;margin:10px 0 0;}',
      '.hx-stale{margin:0;padding:14px 18px;border:1px solid var(--dsw-alias-state-warn-primary);border-radius:2px;background:var(--dsw-alias-bg-layer-2);color:var(--dsw-alias-label-secondary);}',
      '.hx-mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;letter-spacing:0;}',
      '.hx-status-row{display:flex;align-items:center;gap:12px;flex-wrap:wrap;}',
      '.hx-dot{width:8px;height:8px;border-radius:50%;flex:0 0 auto;}',
      '.hx-dot-ok{background:var(--dsw-alias-state-success-primary);}',
      '.hx-dot-warn{background:var(--dsw-alias-state-warn-primary);}',
      '.hx-dot-err{background:var(--dsw-alias-state-error-primary);}',
      '.hx-status-text{font-size:26px;font-weight:200;letter-spacing:0.02em;}',
      '.hx-status-path{margin-left:auto;color:var(--dsw-alias-label-secondary);max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
      '.hx-row{display:flex;align-items:baseline;justify-content:space-between;gap:16px;padding:8px 0;border-bottom:1px solid var(--dsw-alias-border-l1);font-size:13px;font-weight:300;}',
      '.hx-row:last-child{border-bottom:0;}',
      '.hx-row-value{flex:0 0 auto;color:var(--dsw-alias-label-primary);font-variant-numeric:tabular-nums;}',
      '.hx-row-unit{font-size:11px;letter-spacing:0.04em;}',
      '.hx-link{font:inherit;font-weight:300;color:var(--dsw-alias-brand-primary);background:none;border:0;padding:0;cursor:pointer;text-align:left;transition:color 700ms ease-in-out;}',
      '.hx-link:hover{color:var(--dsw-alias-state-success-primary);}',
      '.hx-actions{display:flex;gap:12px;flex-wrap:wrap;}',
      '.hx-btn{font:inherit;font-size:13px;font-weight:300;letter-spacing:0.08em;padding:12px 28px;border-radius:2px;border:1px solid var(--dsw-alias-border-l2);background:transparent;color:var(--dsw-alias-label-primary);cursor:pointer;transition:background-color 700ms ease-in-out,border-color 700ms ease-in-out,color 700ms ease-in-out;}',
      '.hx-btn:hover:not(:disabled){border-color:var(--dsw-alias-state-success-primary);color:var(--dsw-alias-state-success-primary);}',
      '.hx-btn:disabled{opacity:0.45;cursor:default;}',
      '.hx-btn:focus-visible{outline:1px solid var(--dsw-alias-state-success-primary);outline-offset:2px;}',
      '.hx-btn-solid{background:var(--dsw-alias-brand-primary);border-color:var(--dsw-alias-brand-primary);color:var(--dsw-alias-label-primary-foreground);}',
      '.hx-btn-solid:hover:not(:disabled){background:var(--dsw-alias-state-success-primary);border-color:var(--dsw-alias-state-success-primary);color:var(--dsw-alias-label-primary-foreground);}',
      '.hx-chips{display:flex;flex-wrap:wrap;gap:8px;}',
      '.hx-chip{display:inline-flex;align-items:center;gap:8px;font-size:12px;font-weight:300;padding:6px 12px;border:1px solid var(--dsw-alias-border-l1);border-radius:2px;background:var(--dsw-alias-bg-layer-1);color:var(--dsw-alias-label-primary);}',
      '.hx-chip-count{font-size:11px;color:var(--dsw-alias-label-secondary);font-variant-numeric:tabular-nums;}',
      '.hx-chip-btn{cursor:pointer;font-family:inherit;transition:border-color 700ms ease-in-out,color 700ms ease-in-out;}',
      '.hx-chip-btn:hover{border-color:var(--dsw-alias-state-success-primary);color:var(--dsw-alias-state-success-primary);}',
      '.hx-chip-btn:focus-visible{outline:2px solid var(--dsw-alias-state-success-primary);outline-offset:2px;}',
      '.hx-subtabs{display:flex;align-items:center;gap:8px;margin:0 0 24px;}',
      '.hx-subtab{font:inherit;font-size:11px;font-weight:300;letter-spacing:0.12em;padding:8px 16px;border:1px solid transparent;border-radius:2px;background:transparent;color:var(--dsw-alias-label-secondary);cursor:pointer;transition:border-color 700ms ease-in-out,color 700ms ease-in-out;}',
      '.hx-subtab:hover{color:var(--dsw-alias-state-success-primary);border-color:var(--dsw-alias-state-success-primary);}',
      '.hx-subtab-on{color:var(--dsw-alias-label-primary);border-color:var(--dsw-alias-border-l1);background:var(--dsw-alias-bg-layer-1);}',
      '.hx-usage{display:flex;flex-direction:column;gap:16px;}',
      '.hx-meta{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 0;}',
    ].join('')

    /* ------------------------------ 右侧栏 ------------------------------ */

    var SIDEBAR_TAB_ID = 'dsh-wiki-notes/search'
    var SIDEBAR_TAB_KIND = 'wiki-notes-search'

    function WikiSearchSidebarTab() {
      return h(
        'div',
        { className: 'wn-root wn-sidebar' },
        h(
          'div',
          { className: 'wn-head' },
          h('div', { className: 'wn-title' }, '知识库'),
          h('div', { className: 'wn-sub' }, '在这儿查一遍，看模型为什么会、或者为什么不会想起你的笔记。'),
        ),
        h(WikiSearchPanel, { compact: true }),
      )
    }

    /* ------------------------------ 左侧栏工作台 ------------------------------ */

    var PANEL_ID = 'dsh-kb-viz'
    // 排在「插件」(order 0) 与「自动化任务」(10) 后面：前两项回答「这个软件怎么用」，
    // 知识库回答「我自己的东西在哪」。同一排，但不是第一个该看的东西。
    var PANEL_ORDER = 20

    // 竖排里的一本书。尺寸由宿主给（size），颜色吃 currentColor ——
    // 两个都不写死：写死 px 和色值，换主题时它就跟旁边几个图标不是一套。
    function WikiPanelIcon(props) {
      var size = props !== null && props !== undefined && typeof props.size === 'number' ? props.size : 16
      var active = props !== null && props !== undefined && props.active === true
      return h(
        'svg',
        {
          width: size,
          height: size,
          viewBox: '0 0 36 36',
          fill: 'none',
          stroke: 'currentColor',
          // 选中时描粗一点：展开着、旁边又没有别的高亮时，这是唯一的「你现在在这儿」。
          strokeWidth: active ? 2.6 : 2.1,
          strokeLinecap: 'round',
          strokeLinejoin: 'round',
          'aria-hidden': 'true',
          focusable: 'false',
        },
        h('path', {
          d: 'M18 11.2c-2.3-1.7-5.2-2.4-8.6-2.4v17.4c3.4 0 6.3.7 8.6 2.4 2.3-1.7 5.2-2.4 8.6-2.4V8.8c-3.4 0-6.3.7-8.6 2.4Z',
        }),
        h('path', { d: 'M18 11.2v17.2' }),
      )
    }

    function Kv(props) {
      return h(
        'div',
        { className: 'wn-kv' },
        h('span', { className: 'wn-kv-key' }, props.label),
        h('span', { className: 'wn-kv-value' + (props.mono === true ? ' wn-mono' : '') }, props.value),
      )
    }

    /**
     * 时间戳 → `11-17 17:32`。这一页只关心「最近」，年份可以省。
     *
     * 两套格式得分开处理，混着切字符串就会差出一整个时区：
     *   - 带 `Z` / `+08:00` 的是绝对时刻（`scannedAt` 就是 `toISOString()`），必须换算成本地；
     *   - 调用账本 / 访问账本里写的是本地墙钟（`stampNow()`，不带时区），切字符串才对。
     * 早先一律 `slice(11, 16)`，于是「最近扫描」永远比真实时间早 8 小时。
     */
    function whenText(iso) {
      if (typeof iso !== 'string' || iso.length < 16) return '—'
      if (/(Z|[+-]\d{2}:?\d{2})$/.test(iso)) {
        var parsed = Date.parse(iso)
        if (Number.isFinite(parsed)) {
          var local = new Date(parsed)
          var pad = function (value) {
            return (value < 10 ? '0' : '') + value
          }
          return pad(local.getMonth() + 1) + '-' + pad(local.getDate()) + ' ' + pad(local.getHours()) + ':' + pad(local.getMinutes())
        }
      }
      return iso.slice(5, 16).replace('T', ' ')
    }

    /**
     * 概览页签。
     *
     * 两条纪律，破了任一条这页就得重做：
     *
     * 1) **数字全部来自宿主**。组件只读 `state.overview`，不在前端数标签、不在前端算比例。
     *    前端自己算一套，早晚和工具输出分家 —— 而分家那天两边都「看起来正常」，
     *    谁也证明不了谁错。所以这里一个 `reduce` 都不该有。
     * 2) **只读**。路径、提示词、主题词都在设置页改。这里出现第二个输入框，
     *    就一定会有人改在错的地方，然后问为什么没生效。
     *
     * 视觉跟 `design (1).md`：北欧极简，charcoal 字、warm-white 纸、sand 细线、
     * 2px 直角、无阴影，字重只用 200/300/400，hover 只动边框与底色。
     */
    // 用户第一次装插件时手上没有库。这条提示词就是「甩给 AI 就能建库」的全部内容：
    // 规则在包的 docs/AGENTS.md 里，所以给 URL 不抄正文；位置用宿主给的建议路径（数据盘），
    // 免得顺手建在工作区所在的 C 盘——那份库是私人资料，不该和工作区共用事故面。
    var AGENTS_DOC_URL = 'AGENTS.md'
    function buildPromptAt(root) {
      var where = root === '' ? '一个数据盘上（别放在工作区所在的 C 盘）' : root
      return '照 ' + AGENTS_DOC_URL + ' 的规则，在 ' + where + ' 从零建一个知识库。'
    }

    function WikiPanelStatus(props) {
      // 一个组件出两个一级窗（概览 / 探索），探索里再分标签与关系。
      // 拆成几个组件会让
      // 「读 /state」这段代码抄四遍 —— 四份 state 迟早不同步。
      var view =
        props !== null && typeof props === 'object' && typeof props.view === 'string' ? props.view : 'overview'
      // 「探索」这一个窗里放两张榜：标签是「按主题切」，关系是「按链接切」。
      // 它们同属「看库的结构」，分成两个一级页签只会把导航撑长，不会多出信息。
      var subTuple = useState(
        props !== null && typeof props === 'object' && props.explore === 'relations' ? 'relations' : 'tags',
      )
      var exploreTab = subTuple[0]
      var setExploreTab = subTuple[1]

      // 静态预览（tools/preview.mjs）会直接喂一份 /state 的数据：截图里出现
      // 「读状态失败」比什么都不画更糟，所以给了 data 就不再打接口。
      var seeded =
        props !== null && typeof props === 'object' && props.data !== null && typeof props.data === 'object'
          ? props.data
          : null

      var dataTuple = useState(seeded)
      var data = dataTuple[0]
      var setData = dataTuple[1]

      // 关系窗的「页面关联」。这里是这一页唯一的「详情抽屉」：
      // 枢纽页、孤岛、页面关联里的每一行都落到同一张卡上 ——
      // 三处各写一个弹层，必然出现「同一个页名，三个地方显示三种链接数」。
      var linkTuple = useState({ name: '', data: null, error: '', loading: false })
      var linkState = linkTuple[0]
      var setLinkState = linkTuple[1]

      function openLinks(name) {
        var wanted = String(name === undefined || name === null ? '' : name).trim()
        if (wanted === '') return
        setLinkState({ name: wanted, data: null, error: '', loading: true })
        apiGet('/links?name=' + encodeURIComponent(wanted), TIMEOUT_MS)
          .then(function (payload) {
            setLinkState({ name: wanted, data: payload, error: '', loading: false })
          })
          .catch(function (failure) {
            setLinkState({
              name: wanted,
              data: null,
              error: failure && failure.message ? failure.message : '没读到这一页的链接',
              loading: false,
            })
          })
      }

      // 概览的「查看异常」：跳探索窗并把子页切到关系。
      // 用一个自增序号而不是布尔值 —— 连点两次也要能再切一次，
      // 布尔值第二次点击是「同一个值」，React 不会重渲染。
      var anomalyTick =
        props !== null && typeof props === 'object' && typeof props.anomalyTick === 'number' ? props.anomalyTick : 0
      useEffect(
        function () {
          if (anomalyTick > 0) setExploreTab('relations')
        },
        [anomalyTick],
      )

      // 首帧就是 load：否则会先闪一下「还没配置」再跳到真实状态。
      var busyTuple = useState(seeded === null ? 'load' : '')
      var busy = busyTuple[0]
      var setBusy = busyTuple[1]

      var noticeTuple = useState(null)
      var notice = noticeTuple[0]
      var setNotice = noticeTuple[1]

      // 正在打开的那一行。面板里不再有「点开一页读正文」——读文件交给你自己的
      // markdown 编辑器，这里只负责把它叫起来，所以只留一个防连点的标记。
      var openBusyTuple = useState('')
      var openBusy = openBusyTuple[0]
      var setOpenBusy = openBusyTuple[1]

      // 切走页签后别再 setState：请求还在路上，往已卸载的组件写 state 只会刷警告。
      var aliveRef = useRef(true)

      var refresh = useCallback(function () {
        setBusy('load')
        return apiGet('/state', SCAN_TIMEOUT_MS)
          .then(function (next) {
            if (aliveRef.current !== true) return
            setData(next)
            setNotice(null)
          })
          .catch(function (error) {
            if (aliveRef.current !== true) return
            setNotice({ tone: 'err', text: '读状态失败：' + error.message })
          })
          .then(function () {
            if (aliveRef.current === true) setBusy('')
          })
      }, [])

      useEffect(
        function () {
          aliveRef.current = true
          if (seeded === null) refresh()
          return function () {
            aliveRef.current = false
          }
        },
        [refresh, seeded],
      )

      function rescan() {
        if (busy !== '') return
        setBusy('scan')
        apiPost('/rescan', {}, SCAN_TIMEOUT_MS)
          .then(function (next) {
            if (aliveRef.current !== true) return
            setData(next)
            setNotice({ tone: 'ok', text: '已重新扫描，缓存作废' })
          })
          .catch(function (error) {
            if (aliveRef.current !== true) return
            setNotice({ tone: 'err', text: '重新扫描失败：' + error.message })
          })
          .then(function () {
            if (aliveRef.current === true) setBusy('')
          })
      }

      // 点一行 = 在那个 .md 的编辑器里打开（系统关联程序）。面板里读正文是另一件事：
      // 读得到字、改不了字，也接不上笔记软件的补全和反链，所以它只能当第二选择，
      // 不能顶替「打开文件」。
      function openFile(file, name, line, heading) {
        if (typeof file !== 'string' || file === '') {
          setNotice({ tone: 'warn', text: '这一行没有文件路径，打不开（旧账本里可能没记 file）' })
          return
        }
        if (openBusy !== '') return
        setOpenBusy(String(name || file))
        // 节级锚点：带行号/节标题时一并交给后端拼 deep link；后端校验 line 合法性。
        var payload = { path: file }
        if (typeof line === 'number' && line > 0) {
          payload.line = line
          if (typeof heading === 'string' && heading !== '') payload.heading = heading
        }
        apiPost('/open', payload, TIMEOUT_MS)
          .then(function (next) {
            if (aliveRef.current !== true) return
            if (next !== null && typeof next === 'object' && next.ok === true) {
              setNotice(null)
              return
            }
            setNotice({ tone: 'err', text: (next && next.error) || '打不开这个文件' })
          })
          .catch(function (error) {
            if (aliveRef.current !== true) return
            setNotice({ tone: 'err', text: '打不开这个文件：' + error.message })
          })
          .then(function () {
            if (aliveRef.current === true) setOpenBusy('')
          })
      }

      var ov = data !== null && data.overview !== null && typeof data.overview === 'object' ? data.overview : null
      var stats = data !== null && data.stats !== null && typeof data.stats === 'object' ? data.stats : {}
      var rootPath = data !== null && typeof data.root === 'string' ? data.root : ''
      var scannedPath = data !== null && typeof data.scannedRoot === 'string' ? data.scannedRoot : ''
      var suggestedPath = data !== null && typeof data.suggestedRoot === 'string' ? data.suggestedRoot : ''
      var connection =
        data === null
          ? ''
          : typeof data.connection === 'string'
            ? data.connection
            : data.ok === true
              ? 'connected'
              : 'unavailable'
      var connText =
        connection === 'connected'
          ? '已连接'
          : connection === 'unconfigured'
            ? '未配置'
            : connection === 'empty'
              ? '目录是空的'
              : connection === 'unavailable'
                ? '不可用'
                : '读取中'
      var connTone =
        connection === 'connected' ? 'ok' : connection === 'unconfigured' || connection === 'empty' ? 'warn' : 'err'
      var prompt = data !== null && data.prompt !== null && typeof data.prompt === 'object' ? data.prompt : null
      var topics = data !== null && Array.isArray(data.topics) ? data.topics : []

      var pages = ov === null ? null : ov.pages
      var index = ov === null ? null : ov.index
      var problems = ov === null ? null : ov.problems
      var relations = ov === null ? null : ov.relations
      var tags = ov !== null && Array.isArray(ov.tags) ? ov.tags : []

      /** 一格数字：小标签在上，大数字在下，注释垫底。 */
      function metric(label, value, note, hint) {
        return h(
          'div',
          { className: 'hx-cell', title: hint || '' },
          h('div', { className: 'hx-label' }, label),
          h('div', { className: 'hx-value' }, String(value)),
          note === '' || note === undefined || note === null ? null : h('div', { className: 'hx-note' }, note),
        )
      }

      /** 一行「名 · 值」：给榜单用（枢纽页、断链目标）。 */
      function rankRow(name, value, label, onPick) {
        return h(
          'div',
          { className: 'hx-row', key: 'r-' + name },
          onPick === undefined
            ? h('span', { className: 'hx-row-name' }, name)
            : h(
                'button',
                { type: 'button', className: 'hx-link', onClick: onPick },
                name,
              ),
          value === '' || value === undefined || value === null
            ? null
            : h(
                'span',
                { className: 'hx-row-value' },
                String(value),
                label === '' || label === undefined ? null : h('span', { className: 'hx-row-unit' }, ' ' + label),
              ),
        )
      }

      function section(title, note, children) {
        return h(
          'section',
          { className: 'hx-sec' },
          h(
            'div',
            { className: 'hx-sec-head' },
            h('h2', { className: 'hx-h' }, title),
            note === '' || note === undefined || note === null ? null : h('span', { className: 'hx-sec-note' }, note),
          ),
          children,
        )
      }

      // 宿主还没算 overview（多半是进程还停在旧版本）：这时下面的数字只能显示「—」，
      // 不解释一句，人只会以为库是空的。
      var staleHost =
        data !== null && ov === null
          ? h(
              'div',
              { className: 'hx-note hx-stale' },
              '这一页要宿主重算一遍才有数：重启一次 DSH（宿主侧这轮新增了概览统计），回来刷新这个面板。',
            )
          : null

      var statusCard = h(
        'div',
        { className: 'hx-card hx-card-lead' },
        h(
          'div',
          { className: 'hx-status-row' },
          h('span', { className: 'hx-dot hx-dot-' + connTone }),
          h('span', { className: 'hx-status-text' }, connText),
          data === null || scannedPath === '' ? null : h('span', { className: 'hx-mono hx-status-path' }, scannedPath),
        ),
        data === null
          ? h('p', { className: 'hx-note' }, '正在读库状态…')
          : connection === 'unconfigured'
            ? h(
                'div',
                { className: 'hx-empty' },
                h('p', { className: 'hx-note' }, '还没有库。把这句话甩给你的 AI：'),
                h('code', { className: 'hx-prompt' }, buildPromptAt(suggestedPath)),
                h(
                  'div',
                  { className: 'hx-actions-row' },
                  h(CopyButton, {
                    text: buildPromptAt(suggestedPath),
                    label: '复制这句话',
                    doneLabel: '已复制',
                    className: 'hx-btn',
                  }),
                ),
                h('p', { className: 'hx-note' }, '建好之后，在 设置 →「知识库」填上那个文件夹（建在建议位置的话，插件下次启动会自己认到）。'),
              )
            : connection === 'empty'
              ? h(
                  'div',
                  { className: 'hx-empty' },
                  h(
                    'p',
                    { className: 'hx-note' },
                    '这个目录里一个 .md 都没有：' + (scannedPath === '' ? '（路径没给）' : scannedPath) +
                      '。要么路径指错了，要么库还没建。',
                  ),
                  h('code', { className: 'hx-prompt' }, buildPromptAt(suggestedPath)),
                  h(
                    'div',
                    { className: 'hx-actions-row' },
                    h(CopyButton, {
                      text: buildPromptAt(suggestedPath),
                      label: '复制这句话',
                      doneLabel: '已复制',
                      className: 'hx-btn',
                    }),
                  ),
                  h('p', { className: 'hx-note' }, '已经有笔记放在别处？去 设置 →「知识库」把路径改成那个文件夹。'),
                )
              : connection === 'unavailable'
              ? h('p', { className: 'hx-note' }, '配置好了，但这一轮没读出来：' + String((data && data.error) || '未知原因'))
              : h(
                  'p',
                  { className: 'hx-note' },
                  '发现 ' + String(index === null ? 0 : index.discovered) + ' 个文件 · 读到 ' +
                    String(pages === null ? 0 : pages.all) + ' 页 · ' + bytesLabel(pages === null ? 0 : pages.bytes),
                ),
        scannedPath !== '' && rootPath !== '' && scannedPath !== rootPath
          ? h('p', { className: 'hx-note' }, '设置里配的是 ' + rootPath + '，实际扫的是上面那条。')
          : null,
      )

      var countsSection = section(
        '页面数量',
        '只数这一份库，不估',
        h(
          'div',
          { className: 'hx-grid' },
          metric('可检索页面', pages === null ? '—' : pages.searchable, '超大页没读正文，不算在内', '读进正文的页数 = 总页数 − 超大页'),
          metric('资料页面', pages === null ? '—' : pages.resources, '类型写着「资料」的页'),
          metric('小节', pages === null ? '—' : pages.sections, '正文里 ## 的数量'),
          metric('体积', pages === null ? '—' : bytesLabel(pages.bytes), '正文合计'),
        ),
      )

      var indexSection = section(
        '索引状态',
        '扫描只在启动与改动后发生',
        h(
          'div',
          { className: 'hx-grid' },
          metric('最近扫描', index === null ? '—' : whenText(index.scannedAt), '本地时间'),
          metric('耗时', index === null ? '—' : String(index.scannedMs) + ' ms', '扫一遍整库'),
          metric('发现文件', index === null ? '—' : index.discovered, '目录里数到的 .md'),
          metric('跳过', index === null ? '—' : index.skipped, '不算页面、也不进索引'),
        ),
      )

      var problemItems = [
        [
          '红链',
          problems === null ? '—' : String(problems.brokenTotal),
          problems === null ? '' : '涉及 ' + String(problems.brokenPages) + ' 页',
          '正文里 [[指向不存在的页]]：指向的页没有，或名字写错了',
        ],
        ['不可读取', problems === null ? '—' : String(problems.unreadable), '权限/编码读不进来', '这些页既搜不到、也不会报错，只在扫描统计里出现'],
        ['超大页面', problems === null ? '—' : String(problems.oversized), '只记文件名，不读正文', '超过体积上限的页不会进索引 —— 搜不到它不等于它不存在'],
        ['重名', problems === null ? '—' : String(problems.duplicates), '同名不同目录', '名字撞了，[[]] 只能指到其中一个'],
      ]
      var problemsSection = section(
        '内容问题',
        problems === null || problems.brokenTotal + problems.unreadable + problems.oversized + problems.duplicates === 0
          ? '这一轮没发现'
          : '要修的地方',
        h(
          'div',
          { className: 'hx-grid' },
          problemItems.map(function (item) {
            return metric(item[0], item[1], item[2], item[3])
          }),
        ),
      )

      // 使用情况：数字全部来自宿主算好的 usage（调用账本那一本），
      // 这里一个 reduce 都没有 —— 前端再算一遍就会出现第二个口径。
      var usage =
        data !== null && typeof data === 'object' && data.usage !== null && typeof data.usage === 'object'
          ? data.usage
          : null
      var usageTools =
        usage === null || !Array.isArray(usage.byTool)
          ? ''
          : usage.byTool
              .map(function (item) {
                return String(item.tool) + ' ' + String(item.count)
              })
              .join(' · ')
      var usageSource = usage !== null && usage.bySource !== null && typeof usage.bySource === 'object' ? usage.bySource : null
      var usageSection = section(
        '使用情况',
        usage === null
          ? '宿主还没报这一块（重启一次 DSH）'
          : usage.ok === false
            ? '这本账读不出来'
            : String(usage.rows) + ' 条记录 · 最近一次 ' + whenText(usage.lastAt),
        h(
          'div',
          { className: 'hx-usage' },
          h(
          'div',
          { className: 'hx-grid' },
          metric(
            '模型调用',
            usageSource === null ? '—' : String(usageSource.model),
            '真正走了工具的',
            '这是模型自己调的次数。和你手动点在面板里查的分开算 —— 混在一起，「模型用了多少」就成了没法核对的数。',
          ),
          metric(
            '你自己查的',
            usageSource === null ? '—' : String(usageSource.panel),
            '面板里手动搜',
            '面板里点出来的检索。同一本账，但来源标成 panel，不占模型那一栏。',
          ),
          metric(
            '零命中率',
            usage === null || usage.zeroRate === null || typeof usage.zeroRate !== 'number'
              ? '—'
              : String(Math.round(usage.zeroRate * 100)) + '%',
            usage === null ? '' : String(usage.zeroHit) + ' / ' + String(usage.hitsKnown) + ' 次知道结果',
            '只算有「命中几页」这回事的调用（检索类）。分母为 0 时显示「—」：一次都没查过，不等于查一次都没命中。',
          ),
          metric(
            '今天',
            usage !== null && usage.today !== null && Number.isFinite(usage.today.calls) ? String(usage.today.calls) : '—',
            usage !== null && usage.today !== null && typeof usage.today.today === 'string' ? usage.today.today.slice(5) : '',
            '今天（本地日期）记了几条。跨天自己会归零，不用手动清。',
          ),
          ),
          usageTools === ''
            ? null
            : h('p', { className: 'hx-note' }, '按工具：' + usageTools + '。观察（wiki_observe）没被调过就显示 0 —— 那是「没观察」，不是「观察了但没违规」。'),
        ),
      )

      var quickSection = section(
        '快捷操作',
        '',
        h(
          'div',
          { className: 'hx-actions' },
          h(
            'button',
            {
              type: 'button',
              className: 'hx-btn hx-btn-solid',
              onClick: function () {
                if (typeof props.onSearch === 'function') props.onSearch()
              },
            },
            '搜索',
          ),
          h(
            'button',
            {
              type: 'button',
              className: 'hx-btn',
              onClick: function () {
                if (typeof props.onCalls === 'function') props.onCalls()
              },
            },
            '调用记录',
          ),
          h(
            'button',
            {
              type: 'button',
              className: 'hx-btn',
              onClick: function () {
                if (typeof props.onAnomaly === 'function') props.onAnomaly()
              },
            },
            '查看异常',
          ),
          h(
            'button',
            { type: 'button', className: 'hx-btn', disabled: busy !== '', onClick: refresh },
            busy === 'load' ? '读取中…' : '刷新',
          ),
          h(
            'button',
            { type: 'button', className: 'hx-btn', disabled: busy !== '', onClick: rescan },
            busy === 'scan' ? '扫描中…' : '重新扫描',
          ),
          h(
            'p',
            { className: 'hx-note' },
            '路径、提示词开关、主题词规则都在 设置 →「知识库」里改。这一页只读 —— 改的地方只有一个，省得两处各说一套。',
          ),
        ),
      )

      var tagsSection = section(
        '主题与标签',
        ov === null ? '' : String(tags.length) + ' / ' + String(ov.tagTotal) + ' 个标签' + (topics.length > 0 ? ' · 提示词里的主题词 ' + String(topics.length) + ' 个' : ''),
        tags.length === 0
          ? h('p', { className: 'hx-note' }, '这一份库里还没有页写「标签」字段。写了才会在这里出现，也才会进标签筛选。')
          : h(
              'div',
              { className: 'hx-chips' },
              tags.map(function (item) {
                return h(
                  'button',
                  {
                    className: 'hx-chip hx-chip-btn',
                    key: 'tag-' + item.tag,
                    type: 'button',
                    title: '用「' + String(item.tag) + '」去检索',
                    onClick: function () {
                      if (typeof props.onPickTag === 'function') props.onPickTag(String(item.tag))
                    },
                  },
                  String(item.tag),
                  h('span', { className: 'hx-chip-count' }, String(item.count)),
                )
              }),
            ),
        prompt !== null && prompt.enabled === false
          ? h('p', { className: 'hx-note' }, '提示词开关是关的：主题词不占上下文。')
          : null,
      )

      // 标签共现：从「一个标签」走到「相邻主题」。
      // 用途不是给标签做管理，而是回答「我还写过什么和它一起出现的东西」——
      // 这是检索平时答不上来的问题（检索只认字面命中）。
      var coRows = tags
        .map(function (item) {
          var partners = Array.isArray(item.with) ? item.with : []
          if (partners.length === 0) return null
          return h(
            'div',
            { className: 'hx-row hx-co-row', key: 'co-' + String(item.tag) },
            h(
              'button',
              {
                type: 'button',
                className: 'hx-co-head',
                title: '用「' + String(item.tag) + '」去检索',
                onClick: function () {
                  if (typeof props.onPickTag === 'function') props.onPickTag(String(item.tag))
                },
              },
              String(item.tag),
            ),
            h(
              'div',
              { className: 'hx-co-list' },
              partners.map(function (partner) {
                return h(
                  'button',
                  {
                    type: 'button',
                    className: 'hx-chip hx-chip-btn hx-chip-sm',
                    key: 'co-' + String(item.tag) + '-' + String(partner.tag),
                    title: '一起查「' + String(item.tag) + ' ' + String(partner.tag) + '」',
                    onClick: function () {
                      if (typeof props.onPickTag === 'function') {
                        props.onPickTag(String(item.tag) + ' ' + String(partner.tag))
                      }
                    },
                  },
                  String(partner.tag),
                  h('span', { className: 'hx-chip-count' }, String(partner.count)),
                )
              }),
            ),
          )
        })
        .filter(function (row) {
          return row !== null
        })

      var tagCoSection = section(
        '标签共现',
        ov === null || ov.tagPages === undefined || ov.tagPages === null
          ? ''
          : '有标签 ' + String(ov.tagPages.tagged) + ' 页 · 没标签 ' + String(ov.tagPages.untagged) + ' 页',
        coRows.length === 0
          ? h('p', { className: 'hx-note' }, '还没有两个标签同时出现在一页里 —— 共现要两页以上的交叉才看得出来。')
          : h(
              'div',
              { className: 'hx-list' },
              coRows,
              h('p', { className: 'hx-note' }, '左边是高频标签，右边是跟它一起出现最多的标签（数字是共同出现的页数）。'),
            ),
      )

      var relationsSection = section(
        '知识关系',
        relations === null ? '' : String(relations.links) + ' 条链接',
        h(
          'div',
          { className: 'hx-grid hx-grid-2' },
          h(
            'div',
            { className: 'hx-card hx-pad' },
            h('div', { className: 'hx-label' }, '枢纽页'),
            relations !== null && relations.hubPages.length > 0
              ? h(
                  'div',
                  { className: 'hx-list' },
                  relations.hubPages.map(function (item) {
                    return rankRow(item.name, item.inlinks, '页指向它', function () {
                      openFile(item.file, item.name)
                    })
                  }),
                )
              : h('p', { className: 'hx-note' }, '没有页被别的页引用。'),
          ),
          h(
            'div',
            { className: 'hx-card hx-pad' },
            h('div', { className: 'hx-label' }, '孤岛 · ' + (relations === null ? '—' : String(relations.orphans)) + ' 页没人链'),
            relations !== null && relations.orphanSample.length > 0
              ? h(
                  'div',
                  { className: 'hx-list' },
                  relations.orphanSample.map(function (item) {
                    return rankRow(item.name, '', '', function () {
                      openFile(item.file, item.name)
                    })
                  }),
                )
              : h('p', { className: 'hx-note' }, '每一页都至少被链到过一次。'),
          ),
          h(
            'div',
            { className: 'hx-card hx-pad' },
            h('div', { className: 'hx-label' }, '最该先补的页'),
            relations !== null && relations.brokenTargets.length > 0
              ? h(
                  'div',
                  { className: 'hx-list' },
                  relations.brokenTargets.map(function (item) {
                    return rankRow(item.name, item.count, '处断链')
                  }),
                )
              : h('p', { className: 'hx-note' }, '没有断链目标。'),
          ),
        ),
      )

      // 「页面关联」：三列 + 红链。点任一页名 = 看那个页的链接（顺着走），
      // 点「打开」= 交给系统默认程序。前者是探索，后者是干活，两件事不合并。
      var linkCol = function (label, items, empty) {
        return h(
          'div',
          { className: 'hx-card hx-pad hx-link-col' },
          h('div', { className: 'hx-label' }, label + ' · ' + String(items.length)),
          items.length === 0
            ? h('p', { className: 'hx-note' }, empty)
            : h(
                'div',
                { className: 'hx-list' },
                items.map(function (item) {
                  return h(
                    'div',
                    { className: 'hx-link-row', key: label + '-' + String(item.name) },
                    h(
                      'button',
                      {
                        type: 'button',
                        className: 'hx-link-name',
                        title: '看「' + String(item.name) + '」这一页的链接',
                        onClick: function () {
                          openLinks(item.name)
                        },
                      },
                      String(item.name),
                    ),
                    typeof item.file === 'string' && item.file !== ''
                      ? h(
                          'button',
                          {
                            type: 'button',
                            className: 'hx-row-act',
                            title: '用系统默认程序打开这一页',
                            onClick: function () {
                              openFile(item.file, item.name)
                            },
                          },
                          '打开',
                        )
                      : null,
                  )
                }),
              ),
        )
      }

      var linkBody = null
      if (linkState.loading) {
        linkBody = h('p', { className: 'hx-note' }, '读取中…')
      } else if (linkState.error !== '') {
        linkBody = h('p', { className: 'hx-note hx-bad' }, linkState.error)
      } else if (linkState.data !== null) {
        var graph = linkState.data
        linkBody = h(
          'div',
          { className: 'hx-links-body' },
          h(
            'div',
            { className: 'hx-label' },
            String(graph.name) + (graph.type === '' ? '' : ' · ' + String(graph.type)),
          ),
          h(
            'div',
            { className: 'hx-grid hx-grid-3' },
            linkCol('出链', Array.isArray(graph.out) ? graph.out : [], '它没有链到别的页。'),
            linkCol('入链', Array.isArray(graph.inn) ? graph.inn : [], '没有页链到它。'),
            linkCol('双向', Array.isArray(graph.both) ? graph.both : [], '没有互相当回事的页。'),
          ),
          Array.isArray(graph.broken) && graph.broken.length > 0
            ? h(
                'p',
                { className: 'hx-note' },
                '红链 ' + String(graph.broken.length) + ' 个：' + graph.broken.map(function (item) {
                  return String(item.name)
                }).join('、'),
              )
            : h('p', { className: 'hx-note' }, '这一页没有红链。'),
        )
      } else {
        linkBody = h('p', { className: 'hx-note' }, '写一个页名回车，或者点上面任一页 —— 看它指向谁、谁指向它。')
      }

      var linksSection = section(
        '页面关联',
        linkState.data === null ? '入链要逐页扫，所以这一个是现算的' : '点页名顺着走，点「打开」交给编辑器',
        h(
          'div',
          { className: 'hx-card hx-pad' },
          h(
            'div',
            { className: 'hx-link-bar' },
            h('input', {
              className: 'hx-input hx-link-input',
              'aria-label': '页名',
              placeholder: '页名，回车看它的出链与入链',
              value: linkState.name,
              onChange: function (event) {
                setLinkState({ name: event.target.value, data: linkState.data, error: '', loading: false })
              },
              onKeyDown: function (event) {
                if (event.key === 'Enter') openLinks(event.target.value)
              },
            }),
            h(
              'button',
              { type: 'button', className: 'hx-btn', onClick: function () { openLinks(linkState.name) } },
              '查链接',
            ),
          ),
          linkBody,
        ),
      )

      // 探索窗：两张榜共用一个窗口，上面一排小页签切换。
      var EXPLORE_TAB_IDS = ['tags', 'relations']
      var exploreSection = h(
        'div',
        { className: 'hx-explore' },
        h(
          'div',
          { className: 'hx-subtabs', role: 'tablist', 'aria-label': '知识探索' },
          [
            ['tags', '标签'],
            ['relations', '关系'],
          ].map(function (item) {
            return h(
              'button',
              {
                key: item[0],
                id: 'wn-explore-tab-' + item[0],
                type: 'button',
                role: 'tab',
                'aria-controls': 'wn-explore-tabpanel-' + item[0],
                'aria-selected': exploreTab === item[0],
                className: exploreTab === item[0] ? 'hx-subtab hx-subtab-on' : 'hx-subtab',
                onClick: function () {
                  setExploreTab(item[0])
                },
                onKeyDown: function (event) {
                  tabKeyNav(event, exploreTab, EXPLORE_TAB_IDS, setExploreTab)
                },
              },
              item[1],
            )
          }),
        ),
        exploreTab === 'tags'
          ? h(
              'div',
              {
                className: 'hx-pane',
                role: 'tabpanel',
                id: 'wn-explore-tabpanel-tags',
                'aria-labelledby': 'wn-explore-tab-tags',
              },
              tagsSection,
              tagCoSection,
            )
          : h(
              'div',
              {
                className: 'hx-pane',
                role: 'tabpanel',
                id: 'wn-explore-tabpanel-relations',
                'aria-labelledby': 'wn-explore-tab-relations',
              },
              relationsSection,
              linksSection,
            ),
      )

      // 一个组件，三个窗。挤在一起会变成一屏小字：五块计数还没看完，
      // 榜单已经滑出视野了。
      var viewSections = {
        overview: [staleHost, statusCard, countsSection, indexSection, problemsSection, usageSection, quickSection],
        explore: [exploreSection],
        tags: [tagsSection, tagCoSection],
        relations: [relationsSection, linksSection],
      }
      var body = viewSections[view] === undefined ? viewSections.overview : viewSections[view]

      return h(
        'div',
        { className: 'wn-root hx hx-view-' + view },
        notice === null ? null : h(Notice, { tone: notice.tone, message: notice.text }),
        body,
      )
    }

    // 概览是首页：进来先看「这个库现在什么状况」，再决定去查什么。
    // 一级页签只留四个动词：看状态 / 查内容 / 看结构 / 看模型怎么用。
    // 标签和关系都是「看结构」，合成「探索」—— 一级导航撑长了，多出来的不是信息。
    var PANEL_TABS = [
      ['overview', '概览'],
      ['search', '检索'],
      ['explore', '探索'],
      ['calls', '调用记录'],
    ]

    /** 左侧栏点开的那一页：概览做首页，其余各自成窗，都复用现成组件。 */
    function WikiPanel() {
      var tabTuple = useState('overview')
      var tab = tabTuple[0]
      var setTab = tabTuple[1]
      // 从标签点进检索：词 + 序号一起递下去。序号是必须的 —— 同一个词点两次，
      // 只比文本比不出变化，检索面板就再也不会重跑。
      var seedTuple = useState({ text: '', seq: 0 })
      var seed = seedTuple[0]
      var setSeed = seedTuple[1]
      // 「查看异常」的次数：0 → 1 才算一次点击，和 seed 用序号是同一个理由。
      var anomalyTuple = useState(0)
      var anomaly = anomalyTuple[0]
      var setAnomaly = anomalyTuple[1]

      var PANEL_TAB_IDS = PANEL_TABS.map(function (item) { return item[0] })
      var tabs = h(
        'div',
        { className: 'wn-tabs', role: 'tablist', 'aria-label': '知识库分页' },
        PANEL_TABS.map(function (item) {
          return h(
            'button',
            {
              key: item[0],
              id: 'wn-panel-tab-' + item[0],
              type: 'button',
              role: 'tab',
              'aria-controls': 'wn-panel-tabpanel-' + item[0],
              'aria-selected': tab === item[0],
              className: tab === item[0] ? 'wn-tab wn-tab-on' : 'wn-tab',
              onClick: function () {
                setTab(item[0])
              },
              onKeyDown: function (event) {
                tabKeyNav(event, tab, PANEL_TAB_IDS, setTab)
              },
            },
            item[1],
          )
        }),
      )

      return h(
        'div',
        { className: 'wn-root wn-page' },
        h(
          'div',
          { className: 'wn-head' },
          h('div', { className: 'wn-title' }, '知识库'),
          h(
            'div',
            { className: 'wn-sub' },
            '你自己查一遍：走的是同一次检索、同一本账，所以这里看到的命中理由，就是模型为什么会引用那条笔记。',
          ),
        ),
        tabs,
        h(
          'div',
          {
            className: 'wn-tabpanel',
            role: 'tabpanel',
            id: 'wn-panel-tabpanel-' + tab,
            'aria-labelledby': 'wn-panel-tab-' + tab,
          },
          tab === 'search'
            ? h(WikiSearchPanel, { compact: false, seed: seed.text, seedSeq: seed.seq })
            : tab === 'calls'
              ? h(WikiCallsSection, { embedded: true })
              : h(WikiPanelStatus, {
                  // 同一个组件按 view 出不同的窗：概览只摆六块，页面/标签/关系各自成页。
                  view: tab,
                  onSearch: function () {
                    setTab('search')
                  },
                  onPickTag: function (tag) {
                    setSeed({ text: tag, seq: seed.seq + 1 })
                    setTab('search')
                  },
                  onCalls: function () {
                    setTab('calls')
                  },
                  // 「查看异常」要的是「跳过去并且落在关系页」，只 setTab 不够：
                  // 探索窗上次停在标签页时，人会以为自己点错了。
                  onAnomaly: function () {
                    setAnomaly(anomaly + 1)
                    setTab('explore')
                  },
                  anomalyTick: anomaly,
                }),
        ),
      )
    }

    /* ------------------------------ 注册 ------------------------------ */

    function apply(ctx) {
      ctx.effect(function () {
        var id = 'dsh-wiki-notes-styles'
        if (document.getElementById(id) === null) {
          var style = document.createElement('style')
          style.id = id
          style.textContent = CSS
          document.head.appendChild(style)
        }
        return function () {
          var element = document.getElementById(id)
          if (element !== null && element.parentNode !== null) element.parentNode.removeChild(element)
        }
      }, 'dsh-wiki-notes: styles')

      // 「打开知识库页」的跳转。面板藏在左侧竖排图标里，没看说明未必知道点那儿；
      // ui-layout 不在时 selectPanel 无从谈起，按钮也随之不出现（openPanel 一直是空）。
      var layout = null
      if (typeof ctx.inject === 'function') {
        ctx.inject(['layout'], function (owner) {
          layout = owner.get('layout')
        })
      }
      function openPanel() {
        if (layout !== null && layout !== undefined && typeof layout.selectPanel === 'function') {
          if (typeof window !== 'undefined') {
      window.__kbVizPendingTab = 'wiki'
      try { window.dispatchEvent(new CustomEvent('kbviz:open-wiki')) } catch (e) { /* ignore */ }
    }
    layout.selectPanel(PANEL_ID)
        }
      }

      // 设置弹层左侧的一级入口
      ctx.slots.inject('settings.section', function () {
        return ctx.slots.register(
          {
            name: 'settings.section',
            id: 'wiki-notes',
            order: 47,
            label: function () {
              return '知识库'
            },
          },
          function (props) {
            return h(
              WikiNotesSection,
              Object.assign({}, props !== null && props !== undefined ? props : {}, { openPanel: openPanel }),
            )
          },
        )
      })

      // 右侧栏入口：可选能力，坏了也不能连累设置页。
      // 服务不存在时 ctx.inject 的回调根本不会执行 —— 这就是要的故障隔离。
      // 也刻意没把它写进 package.json 的 dsh.client.inject：那会把「侧栏模块在不在」
      // 变成整个客户端包的加载前提，侧栏一缺，连设置页都进不去。
      if (typeof ctx.inject !== 'function') return
      ctx.inject(['sidebarRightTabs'], function (owner) {
        var tabs = owner.get('sidebarRightTabs')
        if (tabs === null || tabs === undefined || typeof tabs.register !== 'function') return
        owner.effect(function () {
          return tabs.register({
            id: SIDEBAR_TAB_ID,
            kind: SIDEBAR_TAB_KIND,
            priority: 'extension',
            title: function () {
              return '知识库'
            },
            guide: [
              {
                order: 100,
                // 侧栏显示的是 guide 这条的标题，不是上面的 title —— 两处必须同一个字符串，
                // 否则页签会写成一句说明（"按关键词查一遍…"）而不是入口名。
                title: function () {
                  return '知识库'
                },
              },
            ],
          })
        }, 'dsh-wiki-notes: sidebar tab type')

        // 必须用 owner 的槽位表登记：本模块的 ctx.slots 属于插件自己的作用域，
        // 往别人的插槽里注册会被静默丢掉。
        var ownerRegister = owner.slots.register.bind(owner.slots)
        owner.slots.inject('sidebar.right.pane.tab', function () {
          return ownerRegister(
            {
              name: 'sidebar.right.pane.tab',
              key: SIDEBAR_TAB_ID,
              inject: function () {
                return {}
              },
            },
            function () {
              return h(WikiSearchSidebarTab, {})
            },
          )
        })
      })
    }

    module.exports = {
      name: 'wiki-notes',
      inject: ['slots'],
      apply: apply,
      // 只给 tools/preview.mjs 用：把面板的零件交出去，好在真 CSS 下渲染一张静态预览。
      // 宿主不看这个键，多一个也不影响加载。
      __preview: {
        TermChip: TermChip,
        SearchHit: SearchHit,
        CiteRow: CiteRow,
        CopyButton: CopyButton,
        Notice: Notice,
        groupHits: groupHits,
        CountRow: CountRow,
        TermRow: TermRow,
        TranslationRow: TranslationRow,
        HitList: HitList,
        EmptyState: EmptyState,
        highlightNodes: highlightNodes,
        bytesLabel: bytesLabel,
        shortTime: shortTime,
        WikiSearchPanel: WikiSearchPanel,
        WikiSearchSidebarTab: WikiSearchSidebarTab,
        WikiCallsSection: WikiCallsSection,
        WikiPanel: WikiPanel,
        WikiPanelIcon: WikiPanelIcon,
        WikiPanelStatus: WikiPanelStatus,
        whenText: whenText,
        WikiGovernancePanel: WikiGovernancePanel,
      },
    }
    return module.exports
  })(require);

  function Panel() {
    const [tab, setTab] = useState(() => {
      try {
        if (typeof window !== 'undefined' && window.__kbVizPendingTab === 'wiki') {
          window.__kbVizPendingTab = null;
          return 'wiki';
        }
      } catch (e) { /* ignore */ }
      return 'overview';
    });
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
    useEffect(() => {
      const openWiki = () => setTab('wiki');
      if (typeof window !== 'undefined' && window.addEventListener) window.addEventListener('kbviz:open-wiki', openWiki);
      return () => { if (typeof window !== 'undefined' && window.removeEventListener) window.removeEventListener('kbviz:open-wiki', openWiki); };
    }, []);

    const partsById = {};
    (partsList || []).forEach(part => { partsById[part.id] = part; });
    const availableViews = partsList === null
      ? []
      : VIEWS.filter(view => { const part = partsById[view[2]]; return !!(part && part.installed && part.enabled); });
    useEffect(() => {
      if (partsList !== null && tab !== 'wiki' && availableViews.length && !availableViews.some(view => view[0] === tab)) {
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
    const scrollPanel = tab !== 'wiki';
    const panelStyle = Object.assign(
      { padding: '12px 14px 18px', fontFamily: 'inherit', display: 'grid', gap: 8, minWidth: 0 },
      scrollPanel ? {
        height: '100%', overflowY: 'auto', overflowX: 'hidden', alignContent: 'start',
        gridAutoRows: 'max-content', boxSizing: 'border-box', minHeight: 0, scrollbarWidth: 'thin',
      } : {},
    );
    return h('div', { className: 'kbv-panel', style: panelStyle },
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
      h('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap' } },
        h('button', {
          key: 'wiki', type: 'button', onClick: () => setTab('wiki'),
          style: {
            padding: '6px 12px', borderRadius: 999, cursor: 'pointer', font: 'inherit', fontSize: 12,
            border: '1px solid ' + (tab === 'wiki' ? T.accent : T.border), background: tab === 'wiki' ? T.surface2 : 'transparent',
            color: tab === 'wiki' ? T.accent : 'inherit', fontWeight: tab === 'wiki' ? 600 : 400,
          },
        }, '知识库'),
        availableViews.map(([id, label]) => h('button', {
          key: id, type: 'button', onClick: () => setTab(id),
          style: {
            padding: '6px 12px', borderRadius: 999, cursor: 'pointer', font: 'inherit', fontSize: 12,
            border: '1px solid ' + (tab === id ? T.accent : T.border), background: tab === id ? T.surface2 : 'transparent',
            color: tab === id ? T.accent : 'inherit', fontWeight: tab === id ? 600 : 400,
          },
        }, label))),
      shownError ? h(AlertCard, { tone: 'danger', title: '读取失败' }, shownError) : null,
      partsList === null && !partsError && tab !== 'wiki' ? h(Card, null, h('div', { style: { fontSize: 12, opacity: 0.65 } }, '读取零件状态…')) : null,
      partsList !== null && !availableViews.length && tab !== 'wiki' ? h(EmptyCard, {
        title: '当前没有已安装并启用的视图零件',
        hint: '请用 kb_viz_parts 工具安装或启用零件；未安装 / 未启用的视图不会注册页签，也不会占用面板空间。',
      }) : null,
      tab === 'overview' && availableViews.some(view => view[0] === 'overview') ? h(OverviewView, { snap, onNavigate: navigate, onRefresh: () => load(true) }) : null,
      tab === 'graph' && availableViews.some(view => view[0] === 'graph') ? h(StarGraph, { snap }) : null,
      tab === 'health' && availableViews.some(view => view[0] === 'health') ? h(HealthView, { snap, section: healthSection, onSection: setHealthSection, onRefresh: () => load(true) }) : null,
      tab === 'devour' && availableViews.some(view => view[0] === 'devour') ? h(DevourTab) : null,
      tab === 'parts' && availableViews.some(view => view[0] === 'parts') ? h(PartsTab, { onChanged: () => { loadParts(); setPartsTick(t => t + 1); }, refreshTick: partsTick }) : null,
      tab === 'wiki' && __wikiNotesModule.__preview && __wikiNotesModule.__preview.WikiPanel
        ? h(__wikiNotesModule.__preview.WikiPanel, {})
        : null,
      h('div', { style: { fontSize: 11, opacity: 0.6, marginTop: 0, lineHeight: 1.6 } },
        '只读元数据快照 · 不含笔记正文 · 数据全程本地 · 点击路径在 Obsidian 打开 · 按需加载：仅已安装且启用的视图注册页签'));
  }

  return {
    inject: ['slots'],
    apply(ctx) {
      if (__wikiNotesModule && typeof __wikiNotesModule.apply === 'function') __wikiNotesModule.apply(ctx);
      if (typeof ctx.effect === 'function') {
        ctx.effect(() => {
          ensureKbvStyles();
          return () => {
            if (typeof document === 'undefined') return;
            const element = document.getElementById(KBV_STYLE_ID);
            if (element && element.parentNode) element.parentNode.removeChild(element);
          };
        }, 'dsh-kb-viz: styles');
      } else {
        ensureKbvStyles();
      }
      ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({ name: 'sidebar.panellist', id: PANEL_ID, order: 7, label: () => '知识库图谱' }, Icon));
      ctx.slots.inject('main', () => ctx.slots.register({ name: 'main', key: PANEL_ID }, Panel));
    },
  };
}});
