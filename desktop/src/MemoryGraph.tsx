import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";

// M1 (user directive 2026-12-08): the plotted memory graph — three zoom
// levels (categories -> subjects/tags -> individual records) as nested
// bubbles, with supersedes lineage edges and a click-revealed side panel.
// Hand-rolled SVG keeps the desktop dependency set unchanged; the layout is
// deterministic radial containment (no physics). ponytail: single ring per
// level, no collision avoidance — add relaxation only if clusters overlap.
//
// Zoom thresholds are ratios of the initial fit scale: 1.0 shows category
// bubbles, >= TAGS_ZOOM reveals subject bubbles, >= MEMORIES_ZOOM reveals
// record bubbles and lineage edges. Records without tags group under an
// honest "Unsorted" bubble — topics are never fabricated.

type GraphMemory = {
  id: string; content: string; category: string; tags: string[]; source: string;
  confidence: number; status: string; created_at: string; updated_at: string;
  access_count: number;
  supersedes_memory_id?: string | null;
  supersession_reason?: string;
  supersedes_memory?: { id: string; content: string; status: string } | null;
};

export const TAGS_ZOOM = 1.5;
export const MEMORIES_ZOOM = 2.4;
export const UNSORTED = "Unsorted";

// Labels grow gently with zoom (sqrt, capped) so they stay readable at
// every level instead of holding one small screen size (user feedback
// 2026-12-08: "text labels stay tiny when I zoom in and out").
const labelGrowth = (ratio: number) => Math.min(Math.sqrt(Math.max(ratio, 1)), 1.6);

// Violet-family lightness ramp (design language, D-030): category identity
// comes from the ramp + label, never from fabricated meaning in the hue.
const CATEGORY_RAMP = [
  "#a996e2", "#8571c9", "#cfc2f0", "#6f5bb5", "#bcaae9",
  "#9681d7", "#5b4a99", "#e0d8f5", "#7a66bd",
];
type MemoryNode = {
  memory: GraphMemory; x: number; y: number; r: number;
  ghost: null | { x: number; y: number; r: number };
};
type TagNode = {
  name: string; x: number; y: number; r: number; count: number;
  unsorted: boolean; memories: MemoryNode[];
};
type CategoryNode = {
  name: string; x: number; y: number; r: number; count: number;
  color: string; tags: TagNode[];
};
type Edge = { key: string; x1: number; y1: number; x2: number; y2: number };
type Layout = {
  categories: CategoryNode[]; edges: Edge[];
  width: number; height: number; cx: number; cy: number;
};

const ring = (count: number, radius: number, index: number) => {
  const angle = -Math.PI / 2 + (index * 2 * Math.PI) / Math.max(count, 1);
  return { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius };
};

function buildLayout(memories: GraphMemory[]): Layout {
  const byCategory = new Map<string, GraphMemory[]>();
  for (const memory of memories) {
    const list = byCategory.get(memory.category) ?? [];
    list.push(memory);
    byCategory.set(memory.category, list);
  }
  const categoryEntries = [...byCategory.entries()].sort(
    (a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
  const categoryRadius = (count: number) => 80 + 18 * Math.sqrt(count);
  const plottedIds = new Set(memories.map(m => m.id));
  const positions = new Map<string, { x: number; y: number }>();

  const maxRadius = Math.max(...categoryEntries.map(([, rows]) => categoryRadius(rows.length)), 1);
  const otherMax = categoryEntries.length > 1
    ? Math.max(...categoryEntries.slice(1).map(([, rows]) => categoryRadius(rows.length)), 1)
    : 0;
  const ringDistance = categoryEntries.length === 1 ? 0 : maxRadius + otherMax + 50;

  const categories: CategoryNode[] = [];
  categoryEntries.forEach(([name, rows], catIndex) => {
    const r = categoryRadius(rows.length);
    const spot = categoryEntries.length === 1
      ? { x: 0, y: 0 }
      : ring(categoryEntries.length, ringDistance, catIndex);
    const cx = spot.x;
    const cy = spot.y;
    // Subjects: distinct tags across the category's records; tagless records
    // collect under an honest Unsorted bubble placed last.
    const tagCounts = new Map<string, GraphMemory[]>();
    const untagged: GraphMemory[] = [];
    for (const memory of rows) {
      const tags = (memory.tags ?? []).filter(tag => typeof tag === "string" && tag.trim());
      if (tags.length === 0) { untagged.push(memory); continue; }
      for (const tag of new Set(tags)) {
        const list = tagCounts.get(tag) ?? [];
        list.push(memory);
        tagCounts.set(tag, list);
      }
    }
    const tagEntries = [...tagCounts.entries()].sort(
      (a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
    if (untagged.length) tagEntries.push([UNSORTED, untagged]);
    const tagRadius = (n: number) => 22 + 7 * Math.sqrt(n);
    const maxTagRadius = Math.max(...tagEntries.map(([, list]) => tagRadius(list.length)), 1);
    const tagRing = Math.max(Math.min(r * 0.52, r - maxTagRadius - 10), maxTagRadius + 6);
    const tags: TagNode[] = [];
    tagEntries.forEach(([tagName, list], tagIndex) => {
      const tagSpot = ring(tagEntries.length, tagRing, tagIndex);
      const tx = cx + tagSpot.x;
      const ty = cy + tagSpot.y;
      const tr = tagRadius(list.length);
      // ponytail: one ring of record dots inside each subject bubble; the
      // API caps a status page at 200, which stays legible at this size.
      const dotR = Math.min(8, tr * 0.24);
      const dotRing = tr * 0.58;
      const memoryNodes: MemoryNode[] = list.map((memory, i) => {
        const dotSpot = ring(list.length, dotRing, i);
        const x = tx + dotSpot.x;
        const y = ty + dotSpot.y;
        positions.set(memory.id, { x, y });
        let ghost: MemoryNode["ghost"] = null;
        if (memory.supersedes_memory_id && !plottedIds.has(memory.supersedes_memory_id)) {
          // The corrected prior record lives outside the plotted status set:
          // a faded ghost keeps the lineage edge honest and visible.
          ghost = { x: x + dotR + 15, y: y + 13, r: 6 };
        }
        return { memory, x, y, r: dotR, ghost };
      });
      tags.push({ name: tagName, x: tx, y: ty, r: tr, count: list.length, unsorted: tagName === UNSORTED, memories: memoryNodes });
    });
    categories.push({
      name, x: cx, y: cy, r, count: rows.length,
      color: CATEGORY_RAMP[catIndex % CATEGORY_RAMP.length], tags,
    });
  });
  // Lineage edges: supersedes links only — the memories API exposes no other
  // relation type, so no other edge is ever drawn.
  const edges: Edge[] = [];
  for (const category of categories) {
    for (const tag of category.tags) {
      for (const node of tag.memories) {
        const priorId = node.memory.supersedes_memory_id;
        if (!priorId) continue;
        const target = positions.get(priorId);
        if (target) {
          edges.push({ key: `supersedes:${node.memory.id}:${priorId}`, x1: node.x, y1: node.y, x2: target.x, y2: target.y });
        } else if (node.ghost) {
          edges.push({ key: `supersedes:${node.memory.id}:ghost`, x1: node.x, y1: node.y, x2: node.ghost.x, y2: node.ghost.y });
        }
      }
    }
  }
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const category of categories) {
    minX = Math.min(minX, category.x - category.r);
    maxX = Math.max(maxX, category.x + category.r);
    minY = Math.min(minY, category.y - category.r);
    maxY = Math.max(maxY, category.y + category.r);
  }
  if (!categories.length) { minX = -100; maxX = 100; minY = -100; maxY = 100; }
  return {
    categories, edges,
    width: maxX - minX + 80, height: maxY - minY + 80,
    cx: (minX + maxX) / 2, cy: (minY + maxY) / 2,
  };
}
type Selection =
  | { kind: "memory"; node: MemoryNode }
  | { kind: "category"; node: CategoryNode }
  | { kind: "tag"; node: TagNode }
  | null;

type Camera = { cx: number; cy: number; s: number };

export function MemoryGraph({ memories, status }: { memories: GraphMemory[]; status: string }) {
  const layout = useMemo(() => buildLayout(memories), [memories]);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const [size, setSize] = useState({ w: 900, h: 520 });
  const [cam, setCam] = useState<Camera | null>(null);
  const [fit, setFit] = useState(1);
  const [panning, setPanning] = useState(false);
  const [selection, setSelection] = useState<Selection>(null);
  const movedRef = useRef(false);
  const touchedRef = useRef(false);
  const prevLayoutRef = useRef<Layout | null>(null);
  const dragRef = useRef<{ x: number; y: number; cx: number; cy: number } | null>(null);

  // Measure the canvas so the initial fit and wheel anchoring are exact.
  useEffect(() => {
    const element = wrapRef.current;
    if (!element) return;
    const observer = new ResizeObserver(entries => {
      const rect = entries[0].contentRect;
      setSize({ w: Math.max(rect.width, 320), h: Math.max(rect.height, 360) });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const fitCamera = useCallback((lay: Layout, box: { w: number; h: number }): Camera => {
    const scale = Math.max(Math.min(box.w / lay.width, box.h / lay.height) * 0.92, 0.05);
    return { cx: lay.cx, cy: lay.cy, s: scale };
  }, []);

  // Refit when the data changes; on resize, keep the user's camera unless
  // they never moved it — a panel opening/closing must not reset the zoom.
  useEffect(() => {
    const dataChanged = prevLayoutRef.current !== layout;
    prevLayoutRef.current = layout;
    if (dataChanged || !touchedRef.current) {
      const next = fitCamera(layout, size);
      touchedRef.current = false;
      setCam(next);
      setFit(next.s);
    }
  }, [layout, size, fitCamera]);

  const ratio = cam ? cam.s / fit : 1;

  const zoomBy = useCallback((factor: number, anchor?: { x: number; y: number }) => {
    touchedRef.current = true;
    setCam(current => {
      if (!current) return current;
      const next = Math.min(Math.max(current.s * factor, fit * 0.4), fit * 16);
      if (next === current.s) return current;
      if (!anchor) return { ...current, s: next };
      const px = anchor.x - size.w / 2;
      const py = anchor.y - size.h / 2;
      const wx = current.cx + px / current.s;
      const wy = current.cy + py / current.s;
      return { cx: wx - px / next, cy: wy - py / next, s: next };
    });
  }, [fit, size]);
  // Native non-passive wheel listener: React's synthetic onWheel cannot
  // preventDefault the page scroll reliably over an SVG canvas.
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const rect = svg.getBoundingClientRect();
      zoomBy(Math.exp(-event.deltaY * 0.0015), {
        x: event.clientX - rect.left,
        y: event.clientY - rect.top,
      });
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, [zoomBy]);

  const onPointerDown = (event: ReactPointerEvent<SVGSVGElement>) => {
    if (event.button !== 0 || !cam) return;
    dragRef.current = { x: event.clientX, y: event.clientY, cx: cam.cx, cy: cam.cy };
    movedRef.current = false;
  };
  const onPointerMove = (event: ReactPointerEvent<SVGSVGElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    if (!movedRef.current) {
      if (Math.abs(dx) + Math.abs(dy) <= 4) return;
      // Capture only once a real drag starts: capturing on pointerdown would
      // retarget the compatibility click and swallow node selections.
      movedRef.current = true;
      touchedRef.current = true;
      setPanning(true);
      event.currentTarget.setPointerCapture(event.pointerId);
    }
    setCam(current => current ? { ...current, cx: drag.cx - dx / current.s, cy: drag.cy - dy / current.s } : current);
  };
  const onPointerUp = (event: ReactPointerEvent<SVGSVGElement>) => {
    dragRef.current = null;
    setPanning(false);
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  };

  const handleSelect = (next: Selection) => {
    // A pan that moved more than a click threshold must not select.
    if (movedRef.current) return;
    setSelection(next);
  };

  // Double-click drills the camera into a bubble: the natural way to bring
  // a cluster's contents into view (wheel/buttons zoom around the cursor or
  // center; this centers the cluster at the level where its children show).
  const focusNode = useCallback((x: number, y: number, targetRatio: number) => {
    touchedRef.current = true;
    setCam({ cx: x, cy: y, s: fit * targetRatio });
  }, [fit]);

  if (!memories.length) {
    return <div className="memory-graph-shell" ref={wrapRef}>
      <div className="memory-graph-empty">No {status} memories to plot yet. Records stored from conversations and manual adds appear here; pending candidates are reviewed in List view.</div>
    </div>;
  }
  const showTags = ratio >= TAGS_ZOOM;
  const showMemories = ratio >= MEMORIES_ZOOM;
  const growth = labelGrowth(ratio);
  const levelName = showMemories ? "Records" : showTags ? "Subjects" : "Categories";
  // Labels size in SCREEN space: dividing by the camera scale (not the fit
  // ratio) keeps them readable regardless of how many bubbles the fit has
  // to shrink for; growth then enlarges them further as zoom deepens.
  const camScale = cam?.s ?? fit;
  const transform = cam
    ? `translate(${size.w / 2} ${size.h / 2}) scale(${cam.s}) translate(${-cam.cx} ${-cam.cy})`
    : undefined;

  return <div className="memory-graph-shell" ref={wrapRef}>
    <div className="memory-graph-canvas-wrap">
        <svg ref={svgRef} className={"memory-graph-canvas" + (panning ? " panning" : "")}
          width={size.w} height={size.h} viewBox={`0 0 ${size.w} ${size.h}`}
          data-zoom={ratio.toFixed(2)}
          role="application" aria-label="Memory graph — zoom through categories, subjects, and records"
          onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp}
          onClick={event => { if (!movedRef.current && event.target === event.currentTarget) setSelection(null); }}>
          <defs>
            {layout.categories.map((category, gradIndex) => (
              <radialGradient key={gradIndex} id={`mg-cat-${gradIndex}`} cx="50%" cy="40%" r="70%">
                <stop offset="0%" stopColor={category.color} stopOpacity="0.34" />
                <stop offset="65%" stopColor={category.color} stopOpacity="0.16" />
                <stop offset="100%" stopColor={category.color} stopOpacity="0.06" />
              </radialGradient>
            ))}
          </defs>
          <g transform={transform}>
            {showMemories && layout.edges.map(edge => (
              <line key={edge.key} className="memory-graph-edge" data-edge={edge.key}
                x1={edge.x1} y1={edge.y1} x2={edge.x2} y2={edge.y2} />
            ))}
            {layout.categories.map((category, catIndex) => (
              <g key={category.name} className="memory-graph-node memory-graph-category"
                data-category={category.name} role="button" tabIndex={0}
                aria-label={`Category ${category.name}: ${category.count} ${status} records`}
                onClick={event => { event.stopPropagation(); handleSelect({ kind: "category", node: category }); }}
                onDoubleClick={event => { event.stopPropagation(); focusNode(category.x, category.y, 1.8); }}
                onKeyDown={event => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    handleSelect({ kind: "category", node: category });
                  }
                }}>
                <circle className="memory-graph-cat-halo" cx={category.x} cy={category.y} r={category.r + 6}
                  fill="none" stroke={category.color} strokeOpacity={0.22} strokeWidth={1.5} />
                <circle cx={category.x} cy={category.y} r={category.r}
                  fill={`url(#mg-cat-${catIndex})`}
                  stroke={category.color}
                  strokeOpacity={selection?.kind === "category" && selection.node.name === category.name ? 1 : 0.9}
                  strokeWidth={selection?.kind === "category" && selection.node.name === category.name ? 3 : 2.5} />
                {/* Semantic zoom: at record level the category identity is
                    carried by the bubble, halo, and legend — its label would
                    collide with subject labels inside the cluster. */}
                {!showMemories && <text className="memory-graph-category-label" x={category.x}
                  y={category.y - category.r + (24 * growth) / camScale}
                  textAnchor="middle" fontSize={(15 * growth) / camScale}>{category.name} · {category.count}</text>}
              </g>
            ))}
            {showTags && layout.categories.flatMap(category => category.tags.map(tag => (
              <g key={`${category.name}|${tag.name}`} className="memory-graph-node memory-graph-tag"
                data-tag={tag.name} role="button" tabIndex={0}
                aria-label={tag.unsorted ? `Untagged records: ${tag.count}` : `Subject ${tag.name}: ${tag.count} ${status} records`}
                onClick={event => { event.stopPropagation(); handleSelect({ kind: "tag", node: tag }); }}
                onDoubleClick={event => { event.stopPropagation(); focusNode(tag.x, tag.y, 2.6); }}
                onKeyDown={event => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    handleSelect({ kind: "tag", node: tag });
                  }
                }}>
                <circle className={"memory-graph-tag-circle" + (tag.unsorted ? " unsorted" : "")}
                  cx={tag.x} cy={tag.y} r={tag.r}
                  strokeWidth={selection?.kind === "tag" && selection.node.name === tag.name ? 3 : 1.5} />
                {/* Subject label at the bubble center: record dots orbit the
                    ring, so the center stays clear at every zoom level. */}
                <text className="memory-graph-tag-label" x={tag.x} y={tag.y + ((12.5 * growth) / camScale) * 0.35}
                  textAnchor="middle" fontSize={(12.5 * growth) / camScale}>{tag.name}</text>
              </g>
            )))}
            {showMemories && layout.categories.flatMap(category => category.tags.flatMap(tag => tag.memories.map(node => (
              // A multi-tag record plots under each of its subjects (the list
              // view does the same); the key must be unique per placement.
              <g key={`${category.name}|${tag.name}|${node.memory.id}`} className="memory-graph-node memory-graph-memory"
                data-memory={node.memory.id} role="button" tabIndex={0}
                aria-label={`Memory: ${node.memory.content.slice(0, 90)}`}
                onClick={event => { event.stopPropagation(); handleSelect({ kind: "memory", node }); }}
                onDoubleClick={event => { event.stopPropagation(); focusNode(node.x, node.y, 3.2); }}
                onKeyDown={event => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    handleSelect({ kind: "memory", node });
                  }
                }}>
                <circle className={"memory-graph-memory-dot" + (selection?.kind === "memory" && selection.node.memory.id === node.memory.id ? " selected" : "")}
                  cx={node.x} cy={node.y} r={node.r}>
                  <title>{node.memory.content}</title>
                </circle>
                {node.ghost && <circle className="memory-graph-ghost" cx={node.ghost.x} cy={node.ghost.y} r={node.ghost.r}
                  role="img" aria-label={`Superseded record outside the current ${status} view`} />}
              </g>
            ))))}
          </g>
        </svg>
        <div className="memory-graph-controls">
          <button type="button" className="quiet-button" aria-label="Zoom in" onClick={() => zoomBy(1.6)}>+</button>
          <button type="button" className="quiet-button" aria-label="Zoom out" onClick={() => zoomBy(1 / 1.6)}>−</button>
          <button type="button" className="quiet-button" aria-label="Reset view" onClick={() => {
            touchedRef.current = false;
            const next = fitCamera(layout, size);
            setCam(next);
            setFit(next.s);
            setSelection(null);
          }}>⤢</button>
        </div>
        <div className="memory-graph-level"><span className="memory-graph-level-name" aria-live="polite">{levelName}</span><span className="memory-graph-level-zoom">{Math.round(ratio * 100)}%</span></div>
        <div className="memory-graph-legend" aria-hidden="true">
          <span className="memory-graph-legend-item"><span className="memory-graph-swatch swatch-category" />Category</span>
          <span className="memory-graph-legend-item"><span className="memory-graph-swatch swatch-subject" />Subject</span>
          <span className="memory-graph-legend-item"><span className="memory-graph-swatch swatch-record" />Record</span>
          <span className="memory-graph-legend-item"><span className="memory-graph-swatch swatch-lineage" />Lineage</span>
        </div>
        {selection && <aside className="memory-graph-panel" aria-label="Memory details">
        <div className="memory-graph-panel-top">
          <h3>{selection.kind === "memory"
            ? (selection.node.memory.content.length > 60 ? selection.node.memory.content.slice(0, 60).trimEnd() + "…" : selection.node.memory.content)
            : selection.node.name}</h3>
          <button type="button" className="dialog-close" aria-label="Close details" onClick={() => setSelection(null)}>×</button>
        </div>
        {selection.kind === "memory" && <>
          <p className="memory-graph-panel-content">{selection.node.memory.content}</p>
          {selection.node.memory.supersedes_memory_id && <p className="policy-note">Corrects a prior record{selection.node.memory.supersession_reason ? ": " + selection.node.memory.supersession_reason : ""}.{selection.node.memory.supersedes_memory ? ` That record is ${selection.node.memory.supersedes_memory.status}.` : " The prior record is outside the loaded views."}</p>}
          <dl className="mem-detail-grid">
            <div><dt>Category</dt><dd>{selection.node.memory.category}</dd></div>
            <div><dt>Tags</dt><dd>{selection.node.memory.tags && selection.node.memory.tags.length ? selection.node.memory.tags.join(", ") : "none"}</dd></div>
            <div><dt>Source</dt><dd>{selection.node.memory.source}</dd></div>
            <div><dt>Status</dt><dd>{selection.node.memory.status}</dd></div>
            <div><dt>Confidence</dt><dd>{Math.round(selection.node.memory.confidence * 100)}%</dd></div>
            <div><dt>Retrieved</dt><dd>{selection.node.memory.access_count} time{selection.node.memory.access_count === 1 ? "" : "s"}</dd></div>
          </dl>
        </>}
        {selection.kind === "category" && <>
          <p className="policy-note">{selection.node.count} {status} record{selection.node.count === 1 ? "" : "s"} in this category.</p>
          <ul className="memory-graph-excerpts">
            {selection.node.tags.map(tag => <li key={tag.name}><span>{tag.name}{tag.unsorted ? " (untagged)" : ""}</span><span>{tag.count}</span></li>)}
          </ul>
        </>}
        {selection.kind === "tag" && <>
          {selection.node.unsorted
            ? <p className="policy-note">Records without tags yet — they group here until subjects are assigned. Nothing is inferred.</p>
            : <p className="policy-note">Subject “{selection.node.name}”: {selection.node.count} {status} record{selection.node.count === 1 ? "" : "s"}.</p>}
          <ul className="memory-graph-excerpts">
            {selection.node.memories.slice(0, 3).map(node => <li key={node.memory.id}><span>{node.memory.content.length > 90 ? node.memory.content.slice(0, 90).trimEnd() + "…" : node.memory.content}</span></li>)}
          </ul>
          {selection.node.memories.length > 3 && <p className="policy-note">Plus {selection.node.memories.length - 3} more in this subject.</p>}
        </>}
      </aside>}
    </div>
    {memories.length >= 200 && <p className="policy-note memory-graph-cap-note">Plotting the latest 200 {status} records — the API caps each page at 200.</p>}
  </div>;
}