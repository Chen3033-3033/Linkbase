const SVG = "http://www.w3.org/2000/svg";

function html(tag, cls, text) {
  const el = document.createElement(tag);
  el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
}

function svg(tag, attrs) {
  const el = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  return el;
}

const icons = {
  table: "M5 3.5h14a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2ZM3 9h18M3 15h18M10 9v11",
  open: "M6 18 18 6M7 6h11v11",
  minus: "M5 12h14",
  plus: "M5 12h14M12 5v14",
  fit: "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5",
  pan: "M3 12h18M8 7l-5 5 5 5M16 7l5 5-5 5",
};

function icon(name) {
  const el = svg("svg", {viewBox: "0 0 24 24", "aria-hidden": "true", class: "er-icon"});
  el.append(svg("path", {d: icons[name]}));
  return el;
}

function button(cls, title, action) {
  const el = html("button", cls);
  el.type = "button";
  el.title = title;
  el.setAttribute("aria-label", title);
  el.addEventListener("click", action);
  return el;
}

function tableCard(table, foreign, onTable) {
  const card = button("er-card", `開啟資料表「${table.name}」`, () => onTable(table.name));
  const head = html("span", "er-head");
  head.append(icon("table"), html("strong", "er-name", table.name),
    html("span", "er-count", `${table.count.toLocaleString("zh-TW")} 筆`), icon("open"));
  card.append(head);
  const rows = new Map();
  const compound = table.columns.some(column => column.pk > 1);
  for (const {name, type, pk} of table.columns) {
    const row = html("span", "er-field");
    const keys = html("span", "er-keys");
    if (pk) keys.append(html("span", "er-pk", compound ? `PK${pk}` : "PK"));
    if (foreign.has(name)) keys.append(html("span", "er-fk", "FK"));
    row.append(keys, html("span", "er-name", name), html("span", "er-type", type));
    card.append(row);
    rows.set(name, row);
  }
  return {card, rows, table};
}

// Work back from child tables so that each parent sits close to its children.
function layers(nodes, links) {
  const children = new Map([...nodes.keys()].map(name => [name, []]));
  for (const {child, parent} of links) children.get(parent).push(child);
  const depth = new Map();
  function rank(name) {
    if (depth.has(name)) return depth.get(name);
    depth.set(name, 0);
    const level = Math.max(-1, ...children.get(name).map(rank)) + 1;
    depth.set(name, level);
    return level;
  }
  const max = Math.max(0, ...[...nodes.keys()].map(rank));
  const columns = Array.from({length: max + 1}, () => []);
  const isolated = [];
  for (const [name, node] of nodes) {
    if (!rank(name) && !links.some(link => link.child === name)) isolated.push(node);
    else columns[max - rank(name)].push(node);
  }
  for (const node of isolated) {
    if (columns.length < 3 && columns.every(col => col.length)) columns.push([]);
    columns.reduce((a, b) => a.length <= b.length ? a : b).push(node);
  }
  // Align sibling tables with the order of their foreign keys on the right.
  for (let i = columns.length - 2; i >= 0; i--) {
    const order = new Map();
    for (const {table} of columns[i + 1]) {
      for (const {name} of table.columns) {
        for (const link of links) {
          if (link.child === table.name && link.columns[0] === name && !order.has(link.parent)) {
            order.set(link.parent, order.size);
          }
        }
      }
    }
    const position = node => order.get(node.table.name) ?? order.size;
    columns[i].sort((a, b) => position(a) - position(b));
  }
  return columns;
}

function traceLinks(stage, nodes, routes) {
  const canHover = matchMedia("(hover: hover) and (pointer: fine)");
  let hovered, focused;
  function highlight() {
    const target = focused || hovered;
    stage.classList.toggle("er-tracing", Boolean(target));
    for (const el of stage.querySelectorAll(".er-linked")) el.classList.remove("er-linked");
    if (!target) return;
    for (const {from, to, group, link} of routes) {
      if (target !== from.card && target !== to.card && target !== group) continue;
      for (const el of [group, from.card, to.card]) el.classList.add("er-linked");
      for (const name of link.references) from.rows.get(name).classList.add("er-linked");
      for (const name of link.columns) to.rows.get(name).classList.add("er-linked");
    }
  }
  function track(el) {
    el.addEventListener("pointerenter", event => {
      if (event.pointerType === "touch" || !canHover.matches) return;
      hovered = el;
      highlight();
    });
    el.addEventListener("pointerleave", () => {
      if (hovered !== el) return;
      hovered = null;
      highlight();
    });
  }
  for (const {group} of routes) track(group);
  for (const {card} of nodes.values()) {
    const related = routes.filter(r => r.from.card === card || r.to.card === card);
    if (!related.length) continue;
    card.setAttribute("aria-description", related.map(r => r.group.querySelector("title").textContent).join("。"));
    track(card);
    card.addEventListener("focus", () => {
      if (!card.matches(":focus-visible")) return;
      focused = card;
      highlight();
    });
    card.addEventListener("blur", () => {
      focused = null;
      highlight();
    });
  }
}

function draw(stage, tables, links, onTable) {
  stage.classList.remove("er-tracing");
  const lines = svg("svg", {class: "er-lines", "aria-hidden": "true"});
  stage.replaceChildren(lines);
  const nodes = new Map();
  for (const table of tables) {
    const foreign = new Set(links.filter(link => link.child === table.name).flatMap(link => link.columns));
    const node = tableCard(table, foreign, onTable);
    nodes.set(table.name, node);
    stage.append(node.card);
  }

  const columns = layers(nodes, links);
  const pad = 26, gapX = 92, gapY = 32;
  const height = Math.max(...columns.map(col =>
    col.reduce((sum, {card}) => sum + card.offsetHeight + gapY, -gapY)));
  let x = pad;
  columns.forEach((col, index) => {
    const width = Math.max(...col.map(({card}) => card.offsetWidth));
    const content = col.reduce((sum, {card}) => sum + card.offsetHeight + gapY, -gapY);
    let y = (height - content) / 2;
    for (const node of col) {
      node.index = index;
      node.card.style.left = `${x}px`;
      node.card.style.width = `${width}px`;
      node.y = y;
      y += node.card.offsetHeight + gapY;
    }
    x += width + gapX;
  });

  // Route long connections above intervening columns, never through their cards.
  const routes = links.map(link => ({
    link, from: nodes.get(link.parent), to: nodes.get(link.child), group: svg("g", {}),
  }));
  let top = pad;
  for (const route of routes) {
    if (route.to.index !== route.from.index + 1) {
      route.lane = top;
      top += 28;
    }
  }
  for (const node of nodes.values()) node.card.style.top = `${top + node.y}px`;
  const width = x - gapX + pad;
  stage.style.width = `${width}px`;
  stage.style.height = `${top + height + pad}px`;
  const center = (node, field) => {
    const row = node.rows.get(field);
    return node.card.offsetTop + node.card.clientTop + row.offsetTop + row.offsetHeight / 2;
  };
  for (const {link, from, to, group, lane} of routes) {
    const one = to.table.columns.filter(c => c.pk).every(c => link.columns.includes(c.name));
    const title = svg("title", {});
    title.textContent = `${link.child}（${link.columns.join("、")}）→ ${link.parent}（${link.references.join("、")}）`;
    group.append(title);
    link.columns.forEach((column, i) => {
      const a = from.card.offsetLeft + from.card.offsetWidth, b = to.card.offsetLeft;
      const y1 = center(from, link.references[i]), y2 = center(to, column);
      const d = lane
        ? `M${a} ${y1} h20 V${lane} H${b - 20} V${y2} H${b}`
        : `M${a} ${y1} C${a + 53} ${y1}, ${b - 53} ${y2}, ${b} ${y2}`;
      group.append(svg("path", {d}));
      for (const [cx, cy, dx, value] of [[a, y1, 12, "1"], [b, y2, -12, one ? "1" : "N"]]) {
        const text = svg("text", {x: cx + dx, y: cy - 8});
        text.textContent = value;
        group.append(svg("circle", {cx, cy, r: 4, class: dx > 0 ? "er-origin" : "er-target"}), text);
      }
    });
    lines.append(group);
  }
  traceLinks(stage, nodes, routes);
}

export function renderGraph(container, schema, onTable) {
  const panel = html("section", "er-panel");
  const toolbar = html("div", "er-tools");
  const viewport = html("div", "er-viewport");
  viewport.tabIndex = 0;
  viewport.setAttribute("role", "region");
  viewport.setAttribute("aria-label", "資料表關聯圖，可捲動或使用方向鍵移動");
  const canvas = html("div", "er-canvas");
  const stage = html("div", "er-stage");
  canvas.append(stage);
  viewport.append(canvas);
  const legend = html("div", "er-legend");
  legend.append(html("span", "er-pk", "PK"), "主鍵", html("span", "er-fk", "FK"), "外鍵",
    html("span", "er-edge", "1 ── N"), "一對多", html("span", "er-hint", "點選資料表查看內容"));
  panel.append(toolbar, viewport, legend);
  container.replaceChildren(panel);

  const data = schema.tables.filter(table => table.kind === "data");
  const meta = schema.tables.filter(table => table.kind === "meta");
  const tabs = html("div", "er-tabs");
  const dataTab = button("er-tab", "資料表", () => display(data));
  const metaTab = button("er-tab", "來源紀錄", () => display(meta));
  dataTab.textContent = "資料表";
  metaTab.textContent = "來源紀錄";
  if (data.length && meta.length) tabs.append(dataTab, metaTab);
  else tabs.textContent = data.length ? "資料表" : "來源紀錄";
  const caption = html("div", "er-caption");
  const summary = html("span", "er-summary");
  caption.append(tabs, summary);
  const pan = html("span", "er-pan");
  pan.append(icon("pan"), "左右捲動");
  const zoomStatus = html("span", "sr");
  zoomStatus.setAttribute("role", "status");
  const controls = html("div", "er-controls");
  const minus = button("er-tool", "縮小", () => zoom(scale - 0.1));
  const reset = button("er-tool er-reset", "重設為 100%", () => zoom(1));
  const plus = button("er-tool", "放大", () => zoom(scale + 0.1));
  const fit = button("er-tool", "符合視窗", () => zoom(fitScale()));
  minus.append(icon("minus"));
  plus.append(icon("plus"));
  fit.append(icon("fit"));
  controls.append(minus, reset, plus, fit);
  toolbar.append(caption, pan, controls, zoomStatus);

  function updatePan() {
    pan.hidden = viewport.scrollWidth <= viewport.clientWidth;
  }
  new ResizeObserver(updatePan).observe(viewport);

  let scale = 1;
  function fitScale() {
    return Math.min(viewport.clientWidth / stage.offsetWidth, viewport.clientHeight / stage.offsetHeight);
  }
  function zoom(value, preserveCenter = true) {
    const x = (viewport.scrollLeft + viewport.clientWidth / 2 - canvas.offsetLeft) / scale;
    const y = (viewport.scrollTop + viewport.clientHeight / 2 - canvas.offsetTop) / scale;
    scale = Math.max(0.25, Math.min(2, Math.floor(value * 100 + 1e-8) / 100));
    stage.style.transform = `scale(${scale})`;
    canvas.style.width = `${Math.ceil(stage.offsetWidth * scale)}px`;
    canvas.style.height = `${Math.ceil(stage.offsetHeight * scale)}px`;
    reset.textContent = `${Math.round(scale * 100)}%`;
    minus.disabled = scale <= 0.25;
    plus.disabled = scale >= 2;
    if (preserveCenter) {
      viewport.scrollTo(x * scale - viewport.clientWidth / 2, y * scale - viewport.clientHeight / 2);
      zoomStatus.textContent = `關聯圖縮放至 ${reset.textContent}`;
    } else {
      viewport.scrollTo(0, 0);
    }
    updatePan();
  }
  function display(tables) {
    dataTab.setAttribute("aria-pressed", String(tables === data));
    metaTab.setAttribute("aria-pressed", String(tables === meta));
    const names = new Set(tables.map(t => t.name));
    const links = schema.links.filter(link => names.has(link.child) && names.has(link.parent));
    summary.textContent = (data.length ? "" : "尚未匯入資料 · ") + `${tables.length} 張表 · ${links.length} 組外鍵`;
    draw(stage, tables, links, onTable);
    viewport.style.setProperty("--er-needed", stage.style.height);
    zoom(Math.max(0.85, Math.min(1, fitScale())), false);
  }
  display(data.length ? data : meta);
}
