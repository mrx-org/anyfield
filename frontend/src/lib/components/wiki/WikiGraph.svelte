<script lang="ts">
  // The wiki's link graph, laid out and drawn by force-graph (d3-force on a canvas; drag,
  // zoom and pinch are its): a point per note, larger with more links, a line per pair of
  // linked notes, the colour is the top-level folder (legend). Added here: labels, which
  // keep their size and give way where they would overlap, a ring around the open note,
  // and pointing at a note fades all but its neighbours. A click opens it. Images that
  // notes show are left out unless asked for. The tree has the same files for keyboards.
  import ForceGraph from "force-graph";
  import { m } from "../../../paraglide/messages.js";
  import { icons } from "../../icons";
  import { cssRgba, theme } from "../../theme.svelte";
  import type { WikiGraph } from "../../types";
  import { graphData, pointRadius, pointValue, POINT_SIZE, visibleLabels, type GraphLine, type GraphPoint } from "../../wiki";
  import { topFolder } from "../../wiki-paths";

  let {
    graph,
    current,
    images = $bindable(),
    onopen,
  }: { graph: WikiGraph; current: string | null; images: boolean; onopen: (path: string) => void } = $props();

  const FONT = 11;
  const MARGIN = 45;
  // Hues in a fixed order, chosen to stay apart for colour-blind eyes too, one set each
  // for light and dark; the app's themes have too few that do
  const LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
  const DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];

  /** Every folder, also of what is not shown: a folder keeps its colour. Files at the top
   * and folders beyond the palette are grey. */
  const folders = $derived([...new Set(graph.nodes.map((n) => topFolder(n.path)))].sort());
  const colors = $derived.by(() => {
    const palette = theme.dark ? DARK : LIGHT;
    return new Map(folders.map((f, i) => [f, (f && palette[i - (folders[0] ? 0 : 1)]) || "var(--color-muted)"]));
  });

  let box = $state<HTMLElement>();
  let width = $state(0);
  let height = $state(0);
  let chart = $state.raw<ForceGraph<GraphPoint, GraphLine>>();
  let hovered = $state.raw<GraphPoint | null>(null);

  $effect(() => {
    if (!box) return;
    const g = new ForceGraph<GraphPoint, GraphLine>(box)
      .nodeId("path")
      // Its tooltip would take titles as HTML; the labels are drawn below
      .nodeLabel(() => "")
      .nodeRelSize(POINT_SIZE)
      .nodeVal(pointValue)
      // Easier to hit than the point itself
      .nodePointerAreaPaint((p, color, ctx, k) => {
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(p.x!, p.y!, Math.max(pointRadius(p), 12 / k), 0, 2 * Math.PI);
        ctx.fill();
      })
      .onNodeHover((p) => (hovered = p))
      .onNodeClick((p) => onopen(p.path))
      // Laid out before it shows
      .warmupTicks(200)
      .cooldownTime(2000)
      .maxZoom(8);
    g.d3Force("charge")?.strength(-160);
    g.d3Force("link")?.distance(60);
    chart = g;
    return () => {
      chart = undefined;
      g._destructor();
    };
  });

  // All of it in view, with new data and in a new size. force-graph takes both over a
  // moment later, so the first frame that has them fits the view.
  let unfitted = false;
  $effect(() => {
    chart?.graphData(graphData(graph, images));
    unfitted = true;
  });
  $effect(() => {
    if (!width || !height) return;
    chart?.width(width).height(height);
    unfitted = true;
  });
  $effect(() => {
    const g = chart;
    g?.onRenderFramePre((ctx) => {
      const sized = ctx.canvas.clientWidth === width && ctx.canvas.clientHeight === height;
      if (!unfitted || !sized || g.graphData().nodes[0]?.x === undefined) return;
      unfitted = false;
      g.zoomToFit(0, MARGIN);
    });
  });

  $effect(() => {
    if (!chart) return;
    void theme.version;
    const rgba = (color: string, alpha = 1) => {
      const [r, g, b] = cssRgba(color).map((v) => Math.round(v * 255));
      return `rgba(${r},${g},${b},${alpha})`;
    };
    const [text, background] = [rgba("var(--color-text)"), rgba("var(--color-bg)")];
    const line = { normal: rgba("var(--color-muted)", 0.3), faded: rgba("var(--color-muted)", 0.08), lit: rgba("var(--color-text)", 0.7) };
    const full = new Map([...colors].map(([f, c]) => [f, rgba(c)]));
    const faded = new Map([...colors].map(([f, c]) => [f, rgba(c, 0.2)]));
    const at = hovered;
    const open = current;
    const lit = (p: GraphPoint) => !at || p === at || at.neighbours.has(p.path);
    // force-graph has put the points in place of their paths
    const touches = (l: GraphLine) => l.source === at || l.target === at;

    chart
      .nodeColor((p) => (lit(p) ? full : faded).get(p.folder)!)
      .linkColor((l) => (!at ? line.normal : touches(l) ? line.lit : line.faded))
      .linkWidth((l) => (at && touches(l) ? 1.5 : 1))
      .onRenderFramePost((ctx, k) => {
        const points = chart!.graphData().nodes;
        const first = new Set([open, at?.path].filter((p) => p != null));
        const labels = visibleLabels(points, k, first, FONT);
        ctx.textAlign = "center";
        ctx.textBaseline = "top";
        ctx.lineJoin = "round";
        for (const p of points) {
          const r = pointRadius(p);
          if (p.path === open) {
            ctx.beginPath();
            ctx.arc(p.x!, p.y!, r + 3 / k, 0, 2 * Math.PI);
            ctx.strokeStyle = text;
            ctx.lineWidth = 2 / k;
            ctx.stroke();
          }
          if (!labels.has(p.path) || !lit(p)) continue;
          ctx.font = `${first.has(p.path) ? 600 : 400} ${FONT / k}px ${getComputedStyle(box!).fontFamily}`;
          const y = p.y! + r + 4 / k;
          ctx.strokeStyle = background;
          ctx.lineWidth = 3 / k;
          ctx.strokeText(p.title, p.x!, y);
          ctx.fillStyle = text;
          ctx.fillText(p.title, p.x!, y);
        }
      });
  });
</script>

<div class="mb-1 flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs">
  {#each folders as folder (folder)}
    <span class="flex items-center gap-1">
      <span class="size-2.5 rounded-full" style="background: {colors.get(folder)}"></span>{folder || m.wiki_graph_top()}
    </span>
  {/each}
  <label class="ml-auto flex items-center gap-1.5">
    <input type="checkbox" class="checkbox size-3.5" bind:checked={images} />{m.wiki_graph_images()}
  </label>
  <button
    type="button"
    class="btn-icon btn-icon-sm hover:preset-tonal"
    title={m.wiki_graph_fit()}
    aria-label={m.wiki_graph_fit()}
    onclick={() => chart?.zoomToFit(300, MARGIN)}
  >
    <icons.wiki_graph_fit class="size-4" aria-hidden="true" />
  </button>
</div>

<div class="card relative min-h-0 flex-1 overflow-hidden border border-border" bind:clientWidth={width} bind:clientHeight={height}>
  <div bind:this={box} class="absolute inset-0" role="img" aria-label={m.wiki_graph()}></div>
</div>
