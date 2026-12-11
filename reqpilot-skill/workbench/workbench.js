import { mountTable } from '/runtime/components.js';

const $ = id => document.getElementById(id);
const token = new URLSearchParams(location.hash.slice(1)).get('token');
const fields = ['section_no', 'title_en', 'title_zh', 'text_en', 'text_zh', 'locator'];
const names = {heading: '章节', text: '正文', table: '表格', figure: '图片', caption: '图表题注', uncertain: '待核对区域'};
const marks = {heading: '§', text: '¶', table: '▦', figure: '◇', caption: '·', uncertain: '!'};
const precisionNames = {exact: '精确定位', approximate: '近似定位', unlocated: '未定位'};
const layouts = {'top-to-bottom': '单栏顺序', 'two-column-inferred': '双栏顺序 · 待核对', scan: '扫描页'};
let state, restoration, selectedSource, rememberedSource, selectedEntry = -1, page = 1;
let mode = 'source', filter = 'all', bilingual = false, editing = false, dirty = false, busy = false;
let index, children, viewerReady = false, focusAnchors = [], tableUnmounts = [];
const collapsed = new Set();
const expandedScopes = new Set();

function el(tag, cls, value) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (value != null) node.textContent = value;
  return node;
}

function label(id, value) {
  $(id).textContent = value;
}

function toast(value) {
  label('toast', value);
  $('toast').style.display = 'block';
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => $('toast').style.display = 'none', 4500);
}

function apiUrl(path, params = {}) {
  return path + '?' + new URLSearchParams({token, ...params});
}

async function api(path, body) {
  const options = body ? {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-ReqPilot-Token': token},
    body: JSON.stringify(body),
  } : {};
  const response = await fetch(body ? path : apiUrl(path), options);
  const data = await response.json();
  if (!response.ok) throw Error(data.error || '请求失败');
  return data;
}

const entries = () => state.data.entries;
const current = () => entries()[selectedEntry];
const selected = () => index.get(selectedSource);
const physicalPage = block => block.anchors[0].page;
const fmtPage = (start, end) => 'P' + start + ((!end || end === start) ? '' : '–' + end);
const snippet = text => (text || '').trim().split('\n')[0];
const reviewed = block => Boolean(state.data.source_reviews[block.id]?.note);
const titleFor = block => block.kind === 'heading' ? snippet(block.text) :
  index.get(block.caption_id)?.text || snippet(block.text) || (
    block.number ? names[block.kind] + ' ' + block.number : names[block.kind]);

function syncControls() {
  $('save').disabled = busy || !state;
  $('export').disabled = busy || !state?.saved || dirty || !state.data.entries.length;
  $('workbench').inert = busy;
}

function mark() {
  dirty = true;
  label('revision', '未保存修改 · r' + state.revision);
  syncControls();
  summary();
}

function summary() {
  const q = state.quality;
  label('count', entries().length);
  label('reviewed', entries().filter(entry => entry.needs_review === false).length);
  label('coverage', q.pages.filter(p => state.data.page_reviews[String(p.page)]?.checked).length + '/' + q.pages.length);
  label('unmatched', q.pages.reduce((n, p) => n + p.unresolved.length, 0));
  label('verdict', dirty ? '待重新校验' : {PASS: '来源覆盖检查通过', FAIL: '校验失败', REVIEW_REQUIRED: '待人工复核'}[q.verdict]);
  $('verdict').className = 'status ' + (!dirty ? ({PASS: 'pass', FAIL: 'fail'}[q.verdict] || '') : '');
  label('qualityInfo', dirty ? '保存后重新计算质量状态。' : q.errors.concat(q.pending).slice(0, 10).join('\n') || '来源覆盖检查通过。导出时继续校验 Excel。');
}

function rebuildIndex() {
  index = new Map(restoration.blocks.map(block => [block.id, block]));
  children = new Map();
  for (const block of restoration.blocks) {
    const siblings = children.get(block.parent_id) || [];
    siblings.push(block);
    children.set(block.parent_id, siblings);
  }
}

function ancestors(block) {
  const result = [];
  for (let parent = index.get(block.parent_id); parent && !result.includes(parent); parent = index.get(parent.parent_id)) {
    result.push(parent);
  }
  return result;
}

function treeRow({kind, id, depth, active, title, meta, pending, action, expandable, match}) {
  const row = el('div', 'native-hierarchy-tree-row' + (active ? ' is-selected' : ''));
  row.style.setProperty('--tree-depth', depth);
  if (expandable) {
    const toggle = el('button', 'tree-toggle', '›');
    toggle.setAttribute('aria-expanded', String(!collapsed.has(id)));
    toggle.setAttribute('aria-label', '展开或折叠 ' + title);
    toggle.onclick = () => {
      if (collapsed.has(id)) collapsed.delete(id); else collapsed.add(id);
      renderTree();
    };
    row.append(toggle);
  }
  const button = el('button', 'item native-hierarchy-tree-select');
  button.setAttribute('aria-pressed', String(active));
  button.dataset.item = id;
  button.dataset.searchMatch = String(Boolean(match));
  const icon = el('span', 'tree-mark', marks[kind]);
  icon.dataset.kind = kind;
  const body = el('span', 'tree-item-label');
  const heading = el('strong', '', title);
  heading.title = title;
  body.append(heading, el('small', '', meta));
  const dot = el('i', pending ? 'dot' : '');
  if (pending) dot.title = '待复核';
  button.append(icon, body, dot);
  button.onclick = action;
  row.append(button);
  return row;
}

function renderTree() {
  const query = $('search').value.trim().toLocaleLowerCase();
  const rows = [];
  let total, hits;
  if (mode === 'matrix') {
    total = entries().length;
    for (const [i, entry] of entries().entries()) {
      if (query && !fields.some(key => String(entry[key] || '').toLocaleLowerCase().includes(query))) continue;
      if (filter === 'pending' && entry.needs_review === false) continue;
      if (filter === 'page' && !(entry.page <= page && page <= (entry.page_end || entry.page))) continue;
      if (filter === 'visual' && !entry.source_ids?.some(id => ['table', 'figure'].includes(index.get(id)?.kind))) continue;
      rows.push(treeRow({kind: 'text', id: String(i), depth: Math.max(0, (entry.level || 2) - 1),
        active: selectedEntry === i, title: entry.title_en || snippet(entry.text_en) || '新条目',
        meta: (entry.section_no || '未编号') + ' · ' + fmtPage(entry.page, entry.page_end),
        pending: entry.needs_review !== false, action: () => chooseEntry(i), match: true}));
    }
    hits = rows.length;
  } else {
    const treeBlocks = restoration.blocks.filter(block => block.kind !== 'caption');
    const matches = treeBlocks.filter(block => {
      const searchable = [titleFor(block), block.text, block.number,
        ...(block.table?.cells || []).map(cell => cell.text)];
      if (query && !searchable.some(value => String(value || '').toLocaleLowerCase().includes(query))) return false;
      if (filter === 'page' && physicalPage(block) !== page) return false;
      if (filter === 'visual' && !['table', 'figure', 'uncertain'].includes(block.kind)) return false;
      return filter !== 'pending' || (block.kind === 'uncertain' && !reviewed(block));
    });
    const searching = Boolean(query) || filter !== 'all';
    const matchesById = new Set(matches.map(block => block.id));
    const visible = new Set(matchesById);
    for (const block of matches) {
      if (searching) for (const parent of ancestors(block)) visible.add(parent.id);
    }
    for (const block of treeBlocks) {
      if (!visible.has(block.id)) continue;
      const parents = ancestors(block);
      if (!searching && parents.some(parent => collapsed.has(parent.id))) continue;
      rows.push(treeRow({kind: block.kind, id: block.id, depth: parents.length,
        active: selectedSource === block.id, title: titleFor(block),
        meta: names[block.kind] + ' · ' + fmtPage(physicalPage(block)),
        pending: block.kind === 'uncertain' && !reviewed(block),
        expandable: (children.get(block.id) || []).some(child => child.kind !== 'caption'),
        action: () => chooseSource(block.id), match: matchesById.has(block.id)}));
    }
    total = treeBlocks.length;
    hits = matches.length;
  }
  $('entries').replaceChildren(...(rows.length ? rows : [el('div', 'empty', '没有匹配对象')]));
  label('filterResult', hits + ' / ' + total + (mode === 'source' ? ' 个原文对象' : ' 个矩阵条目'));
  label('treeFoot', mode === 'source' ? '按 PDF 阅读顺序' : '供 Excel 导出的人工整理草稿');
  $('collapse').hidden = mode !== 'source';
  label('collapse', collapsed.size ? '展开全部' : '折叠全部');
}

function anchorChip(anchor, action, detail = false) {
  const position = anchor.bbox?.map(n => Math.round(n * 10) / 10).join(', ');
  const button = el('button', 'anchor-chip ' + anchor.precision,
    fmtPage(anchor.page) + ' · ' + precisionNames[anchor.precision] +
      (detail && position ? ' · [' + position + '] pt' : ''));
  button.type = 'button';
  button.title = position ? 'PDF 坐标（pt） ' + position : '仅关联物理页';
  button.onclick = action;
  return button;
}

function linesFor(block) {
  const textbox = el('div', 'origin-lines');
  const lineLeft = Math.min(...block.lines.map(line => line.bbox[0]));
  for (const line of block.lines) {
    const row = el('span', 'origin-line' + (line.list ? ' is-list-line' : ''));
    row.style.setProperty('--line-indent', Math.min(80, Math.max(0, line.bbox[0] - lineLeft)) + 'px');
    for (const run of line.runs) {
      const node = el(run.superscript ? 'sup' : run.subscript ? 'sub' : 'span', '', run.text);
      let wrapper = node;
      if (run.italic) { wrapper = el('em'); wrapper.append(node); }
      if (run.bold) { const emphasis = el('strong'); emphasis.append(wrapper); wrapper = emphasis; }
      row.append(wrapper);
    }
    textbox.append(row);
  }
  return textbox;
}

function cropFor(block) {
  const wrap = el('figure', 'source-crop-wrap');
  const anchor = block.anchors[0];
  if (!anchor.bbox) return el('p', 'source-warning', '此对象没有可信坐标。请打开对应物理页核对。');
  const [x0, y0, x1, y1] = anchor.bbox;
  const image = el('img', 'source-crop');
  image.src = apiUrl('/api/crop', {page: anchor.page, source_sha256: anchor.source_sha256, x0, y0, x1, y1});
  image.alt = index.get(block.caption_id)?.text || (block.kind === 'figure' ? 'PDF 图片区域' : '原文待核对区域');
  image.loading = 'lazy';
  image.onerror = () => image.replaceWith(el('p', 'source-warning', '区域截图读取失败。请核对右侧原始 PDF。'));
  wrap.append(image);
  return wrap;
}

function related(block) {
  return restoration.continuations.filter(link => link.from === block.id || link.to === block.id);
}

function anchorWithKind(anchor, block) {
  return {...anchor, id: block.id, kind: block.kind};
}

function visibleObjects() {
  const block = selected();
  if (mode === 'matrix') {
    const ids = new Set(current()?.source_ids || []);
    for (const id of [...ids]) {
      const node = index.get(id);
      if (node?.caption_id) ids.add(node.caption_id);
      if (node && node.kind !== 'heading' && node.parent_id) ids.add(node.parent_id);
    }
    return restoration.blocks.filter(node => ids.has(node.id));
  }
  if (!block) return restoration.blocks.filter(node => physicalPage(node) === page);
  const heading = block.kind === 'heading' ? block : index.get(block.parent_id);
  let nodes = heading ? [heading, ...(children.get(heading.id) || [])] :
    restoration.blocks.filter(node => physicalPage(node) === physicalPage(block) && !node.parent_id);
  nodes = nodes.filter(node => node.kind !== 'heading' || node.id === heading?.id);
  const ids = new Set(nodes.map(node => node.id));
  ids.add(block.id);
  if (block.target_id) ids.add(block.target_id);
  if (block.caption_id) ids.add(block.caption_id);
  for (const node of nodes) {
    for (const link of related(node)) {
      const target = index.get(link.from === node.id ? link.to : link.from);
      if (target) {
        ids.add(target.id);
        if (target.caption_id) ids.add(target.caption_id);
      }
    }
  }
  return restoration.blocks.filter(node => ids.has(node.id));
}

function renderObject(block) {
  const article = el('article', 'source-object' + (block.id === selectedSource ? ' is-selected' : ''));
  article.id = 'object-' + block.id;
  article.dataset.kind = block.kind;
  const header = el('div', 'object-bar');
  const segment = block.table?.segmentCount > 1 ? ' · 续表 ' + block.table.segmentIndex + '/' + block.table.segmentCount : '';
  header.append(el('span', 'object-kind', names[block.kind] + segment));
  const anchor = block.anchors[0];
  header.append(anchorChip(anchor, () => chooseSource(block.id, false)));
  article.append(header);
  if (block.lines) article.append(linesFor(block));
  if (block.warning) article.append(el('p', 'source-warning', block.warning));
  if (block.kind === 'figure' || block.kind === 'uncertain') article.append(cropFor(block));
  if (block.table) {
    const host = el('div', 'table-host');
    article.append(host);
    const table = {
      ...block.table, sourceNodeId: block.id, sourceOrder: block.order,
      widthPoints: block.table.columnWidthsPoints.reduce((a, b) => a + b, 0),
      heightPoints: block.table.rowHeightsPoints.reduce((a, b) => a + b, 0),
      cells: block.table.cells.map(cell => ({horizontalAlignment: '', verticalAlignment: '', indentLevel: 0, ...cell})),
    };
    const options = pageNumber => {
      selectedSource = block.id;
      navigate(pageNumber, [anchorWithKind(anchor, block)]);
      selectArticle();
      renderTree();
      renderSourceHeader();
      renderSourceReview();
    };
    tableUnmounts.push(mountTable(host, table, restoration.source_sha256, token, options));
    host.addEventListener('click', event => {
      if (event.target.closest('button,a')) return;
      const cellElement = event.target.closest('[data-source-cell]');
      const cell = table.cells.find(c => c.id === cellElement?.dataset.sourceCell);
      if (!cell || getSelection()?.toString()) return;
      document.querySelector('.is-selected-cell')?.classList.remove('is-selected-cell');
      cellElement.classList.add('is-selected-cell');
      selectedSource = block.id;
      selectArticle();
      renderTree();
      renderSourceHeader();
      renderSourceReview();
      navigate(cell.page, [anchorWithKind(cell.anchor, {...block, id: cell.id})]);
    });
  }
  for (const link of related(block)) {
    const target = index.get(link.to === block.id ? link.from : link.to);
    const button = el('button', 'linkbutton', (link.kind === 'table' ? '关联续表' : '疑似跨页段落') + ' · ' + fmtPage(physicalPage(target)));
    button.onclick = () => chooseSource(target.id);
    article.append(button);
  }
  if (bilingual && block.kind !== 'caption') {
    const translations = entries().filter(entry => entry.source_ids?.includes(block.id))
      .filter(entry => block.kind === 'heading' ? entry.title_zh : entry.text_zh);
    for (const entry of translations) {
      const translation = el('div', 'parallel-text');
      translation.append(el('strong', '', '矩阵译文 · ' + entry.section_no),
        document.createTextNode(block.kind === 'heading' ? entry.title_zh : entry.text_zh));
      article.append(translation);
    }
  }
  return article;
}

function renderSourceHeader() {
  const block = selected();
  const entry = mode === 'matrix' ? current() : null;
  const title = entry ? (entry.section_no || '未编号') + ' · ' + (entry.title_en || '新条目') :
    block ? titleFor(block) : '物理页 ' + page;
  label('reviewTitle', title);
  label('objectType', entry ? '矩阵条目' : block ? names[block.kind] : '原文阅读');
  label('selected', entry ? (entry.needs_review === false ? '已人工复核' : '待人工复核') :
    block && reviewed(block) ? '已记录人工复核' : '');
  const source = state.data.source;
  label('versionId', (source.revision ? 'Rev ' + source.revision + ' · ' : '') + 'SHA-256 ' + restoration.source_sha256.slice(0, 12));
  $('versionId').title = restoration.source_sha256;
  label('readingOrder', layouts[restoration.pages[(block ? physicalPage(block) : page) - 1]?.reading_order] || '');
  const bindings = entry ? (entry.source_ids || []).map(id => index.get(id)).filter(Boolean) :
    block ? [block, ...related(block).map(link => index.get(link.from === block.id ? link.to : link.from))] : [];
  $('sourceLinks').replaceChildren(...bindings.flatMap(node => node.anchors.map(anchor =>
    anchorChip(anchor, () => {
      selectedSource = node.id;
      navigate(anchor.page, [anchorWithKind(anchor, node)]);
      selectArticle();
      renderTree();
      renderSourceHeader();
      renderSourceReview();
      document.getElementById('object-' + node.id)?.scrollIntoView({block: 'nearest'});
    }, true))));
  $('add').hidden = mode !== 'source';
  $('add').disabled = !block || block.kind === 'uncertain';
}

function renderSourceReview() {
  const block = selected();
  $('sourceReview').hidden = !block || mode !== 'source';
  if (block) $('sourceNote').value = state.data.source_reviews[block.id]?.note || '';
}

function renderDocument(scrollToSelection = false) {
  renderSourceHeader();
  renderSourceReview();
  for (const unmount of tableUnmounts) unmount();
  tableUnmounts = [];
  const blocks = visibleObjects();
  const scope = selected()?.parent_id || selectedSource || 'page-' + page;
  const limit = expandedScopes.has(scope) ? blocks.length :
    Math.max(90, blocks.findIndex(block => block.id === selectedSource) + 1);
  const visible = blocks.slice(0, limit).map(renderObject);
  if (!visible.length) visible.push(el('p', 'empty', mode === 'matrix' ?
    '此矩阵条目尚未关联原文对象。可在编辑中关联当前对象。' : '该页没有可单独展示的原文对象。'));
  if (limit < blocks.length) {
    const more = el('button', 'button secondary compact', '显示本节剩余对象');
    more.onclick = () => { expandedScopes.add(scope); renderDocument(); };
    visible.push(more);
  }
  if (mode === 'matrix' && current()) {
    const entry = current();
    const excerpt = el('section', 'parallel-text');
    excerpt.append(el('strong', '', '矩阵原文摘录'), document.createTextNode(entry.text_en || '尚未整理'));
    if (bilingual && entry.text_zh) excerpt.append(el('strong', '', '矩阵译文'), document.createTextNode(entry.text_zh));
    visible.unshift(excerpt);
  }
  $('originalObjects').replaceChildren(...visible);
  if (scrollToSelection) document.getElementById('object-' + selectedSource)?.scrollIntoView({block: 'nearest'});
}

function selectArticle() {
  for (const article of $('originalObjects').querySelectorAll('.source-object')) {
    article.classList.toggle('is-selected', article.id === 'object-' + selectedSource);
  }
}

function chooseSource(id, reveal = true, viewerNavigation = true) {
  const block = index.get(id);
  if (!block) return;
  selectedSource = id;
  rememberedSource = id;
  for (const parent of ancestors(block)) collapsed.delete(parent.id);
  renderDocument(reveal);
  renderTree();
  if (viewerNavigation) navigate(physicalPage(block), block.anchors.map(a => anchorWithKind(a, block)));
}

function renderEditor(fill = true) {
  const entry = current();
  $('matrixEditor').hidden = mode !== 'matrix' || !entry;
  $('fields').hidden = !editing;
  $('editEntry').setAttribute('aria-expanded', String(editing));
  label('editEntry', editing ? '完成编辑' : '编辑矩阵条目');
  if (!entry) return;
  label('confirm', entry.needs_review === false ? '取消条目复核' : '标记已复核');
  $('mergeEntry').disabled = selectedEntry >= entries().length - 1;
  const binding = index.get(rememberedSource);
  $('bindSource').disabled = !binding;
  $('bindSource').title = binding ? titleFor(binding) : '请先在原文结构中选择要关联的对象';
  if (fill) {
    for (const key of fields) $(key).value = entry[key] || '';
    $('level').value = entry.level || 2;
    $('entryPage').value = entry.page || page;
    $('entryEnd').value = entry.page_end || entry.page || page;
  }
}

function chooseEntry(i, edit = false) {
  selectedEntry = i;
  editing = edit;
  const entry = current();
  const blocks = (entry.source_ids || []).map(id => index.get(id)).filter(Boolean);
  selectedSource = blocks.find(block => block.kind === 'text')?.id || blocks[0]?.id;
  renderDocument();
  renderTree();
  renderEditor();
  $('reviewScroll').scrollTop = 0;
  const anchors = blocks.flatMap(node => node.anchors.map(a => anchorWithKind(a, node)));
  navigate(entry.page || page, anchors.length ? anchors : [{page: entry.page, precision: 'unlocated'}]);
  if (edit) {
    $('matrixEditor').scrollIntoView({block: 'nearest'});
    $('section_no').focus();
  }
}

function switchMode(next) {
  mode = next;
  if (mode === 'source' && !selectedSource) selectedSource = rememberedSource;
  $('sourceTab').setAttribute('aria-pressed', String(mode === 'source'));
  $('matrixTab').setAttribute('aria-pressed', String(mode === 'matrix'));
  label('paneTitle', mode === 'source' ? '结构化原文' : '需求整理');
  renderTree();
  renderDocument();
  renderEditor();
}

function uncheckedPages() {
  return state.quality.pages.map(snapshot => snapshot.page)
    .filter(number => !state.data.page_reviews[String(number)]?.checked);
}

function pageNoteFrom(template, number) {
  const total = state.quality.pages.length;
  const hasPage = template.includes('{page}');
  const note = template.replaceAll('{page}', String(number)).replaceAll('{total}', String(total));
  return hasPage ? note : note + `（第 ${number} 页）`;
}

function renderPageReview() {
  const snapshot = state.quality.pages[page - 1];
  const review = state.data.page_reviews[String(page)] || {};
  $('pageNote').value = review.note || '';
  label('pageIssues', [snapshot.text_layer ? '含文字层' : '无文字层 · 扫描或空白页',
    snapshot.entries + ' 个相关矩阵条目', snapshot.unmatched.length + ' 个遗漏候选',
    review.checked ? '已记录人工覆盖复核' : '尚未人工复核'].join(' · '));
  $('pageIssues').className = 'notice' + (!review.checked || snapshot.unresolved.length ? ' warn' : '');
  const pendingPages = uncheckedPages();
  $('confirmUncheckedPages').disabled = !pendingPages.length;
  label('batchHint', pendingPages.length
    ? pendingPages.length + ' 页未复核；批量确认会把当前备注作为逐页模板写入。'
    : '所有页面均已记录人工复核。');
  $('candidateDispositions').replaceChildren(...snapshot.unmatched.map(candidate => {
    const line = el('label', 'checkline');
    const check = el('input');
    check.type = 'checkbox';
    check.value = candidate;
    check.checked = (review.excluded_candidates || []).includes(candidate);
    line.append(check, el('span', '', '无需单列 · ' + candidate));
    return line;
  }));
}

function viewerStatus() {
  const local = focusAnchors.filter(a => a.page === page && a.bbox);
  const precision = local.some(a => a.precision === 'approximate') ? 'approximate' :
    local.length ? 'exact' : focusAnchors.length ? 'unlocated' : null;
  const sourceLabel = restoration.pages[page - 1].label;
  label('sourceInfo', fmtPage(page) + (sourceLabel && sourceLabel !== String(page) ? ' · PDF 页标签 ' + sourceLabel : '') +
    ' · ' + (precision ? precisionNames[precision] + (local.length > 1 ? ' · ' + local.length + ' 个区域' : '') : '原始 PDF'));
}

function postViewer() {
  if (!viewerReady) return;
  const overlays = focusAnchors.filter(anchor => anchor.page === page && anchor.bbox).map((anchor, i) => ({
    id: anchor.id + '-' + i, type: {heading: 'header', uncertain: 'issue', caption: 'text'}[anchor.kind] || anchor.kind,
    bbox: anchor.bbox, sourceBounds: restoration.pages[page - 1].bounds,
    label: anchor.kind === 'uncertain' ? '待核对' : '',
    precision: anchor.precision.toUpperCase(), selected: true, focus: true,
  }));
  $('viewer').contentWindow.postMessage({type: 'REQPILOTX_PDF_NAVIGATE', page, overlays}, location.origin);
}

function navigate(number, anchors = []) {
  if (!Number.isInteger(number) || number < 1 || number > restoration.pages.length) return;
  page = number;
  focusAnchors = anchors;
  viewerStatus();
  renderPageReview();
  if (filter === 'page') renderTree();
  postViewer();
}

function onViewerMessage(event) {
  if (!restoration || event.source !== $('viewer').contentWindow || event.origin !== location.origin) return;
  const message = event.data;
  if (message.type === 'pdf-viewer-ready') {
    viewerReady = true;
    postViewer();
  }
  if (message.type === 'pdf-page-changed' && message.page !== page) {
    const candidates = restoration.blocks.filter(block => physicalPage(block) === message.page);
    const prior = selected();
    if (mode === 'source') {
      const target = related(prior || {}).map(link => index.get(link.from === prior?.id ? link.to : link.from))
        .find(block => physicalPage(block) === message.page)
        || candidates.find(b => b.kind === 'heading') || candidates[0];
      selectedSource = target?.id;
      if (target) for (const parent of ancestors(target)) collapsed.delete(parent.id);
      renderDocument();
      $('reviewScroll').scrollTop = 0;
      navigate(message.page, target?.anchors.map(a => anchorWithKind(a, target)) || []);
    } else navigate(message.page, focusAnchors);
    renderTree();
  }
  if (message.type === 'reqpilot-pdf-point') {
    const [x0, y0, x1, y1] = restoration.pages[page - 1].bounds;
    const x = x0 + message.x * (x1 - x0), y = y0 + message.y * (y1 - y0);
    const candidates = restoration.blocks.filter(block => block.anchors.some(anchor => {
      const b = anchor.bbox;
      return anchor.page === page && b && b[0] <= x && x <= b[2] && b[1] <= y && y <= b[3];
    }));
    candidates.sort((a, b) => {
      const area = block => { const r = block.anchors[0].bbox; return (r[2] - r[0]) * (r[3] - r[1]); };
      return area(a) - area(b);
    });
    if (candidates.length) {
      if (mode !== 'source') switchMode('source');
      chooseSource(candidates[0].target_id || candidates[0].id);
      $('entries').querySelector('[aria-pressed="true"]')?.scrollIntoView({block: 'nearest'});
    }
  }
}

function invalidate(entry) {
  entry.needs_review = true;
  delete entry.human_review;
  for (let n = entry.page; n <= (entry.page_end || entry.page); n++) {
    delete state.data.page_reviews[String(n)];
  }
  mark();
}

function changeEntry(key, value) {
  const entry = current();
  if (!entry || entry[key] === value) return;
  entry[key] = value;
  invalidate(entry);
  renderSourceHeader();
  renderTree();
  renderEditor(false);
}

for (const key of fields) $(key).oninput = () => changeEntry(key, $(key).value);
$('level').onchange = () => changeEntry('level', Number($('level').value));
for (const [id, key] of [['entryPage', 'page'], ['entryEnd', 'page_end']]) {
  $(id).onchange = () => {
    const entry = current();
    const value = Math.max(1, Math.min(restoration.pages.length, Number($(id).value) || 1));
    if (entry[key] !== value) {
      invalidate(entry);
      entry[key] = value;
      if (entry.page_end < entry.page) entry.page_end = entry.page;
      entry.source_ids = entry.source_ids.filter(sourceId => {
        const block = index.get(sourceId);
        return block && physicalPage(block) >= entry.page && physicalPage(block) <= entry.page_end;
      });
      chooseEntry(selectedEntry, true);
    }
  };
}

$('editEntry').onclick = () => {
  editing = !editing;
  renderEditor();
  renderDocument();
};
$('confirm').onclick = () => {
  const entry = current();
  if (!entry) return;
  entry.needs_review = entry.needs_review === false;
  if (entry.needs_review) delete entry.human_review;
  else entry.human_review = {source_sha256: restoration.source_sha256, recorded_at: new Date().toISOString()};
  mark();
  renderEditor(false);
  renderSourceHeader();
  renderTree();
};
$('bindSource').onclick = () => {
  const entry = current(), block = index.get(rememberedSource);
  if (!entry || !block) return;
  const number = physicalPage(block);
  entry.page = Math.min(entry.page, number);
  entry.page_end = Math.max(entry.page_end || entry.page, number);
  entry.source_ids = [...new Set([...(entry.source_ids || []), block.id])];
  entry.source_binding = 'human-linked';
  invalidate(entry);
  chooseEntry(selectedEntry, true);
};
$('add').onclick = () => {
  const block = selected();
  if (!block) return;
  const number = physicalPage(block);
  const parent = index.get(block.parent_id);
  const id = block.number && block.kind === 'heading' ? block.number : parent?.number;
  let section = id || 'P' + number;
  for (let i = 1; entries().some(entry => entry.section_no === section); i++) section = (id || 'P' + number) + '-' + i;
  entries().push({
    section_no: section, level: 2, page: number, page_end: number,
    title_en: block.title || parent?.title || (block.kind === 'text' ? '' : titleFor(block)),
    title_zh: '', text_en: block.kind === 'heading' ? block.lines.slice(1).map(l => l.text).join('\n') : block.text || '',
    text_zh: '', locator: fmtPage(number) + ' ' + block.id,
    needs_review: true, source_ids: [block.id], source_binding: 'human-linked',
  });
  invalidate(entries().at(-1));
  switchMode('matrix');
  chooseEntry(entries().length - 1, true);
};
$('splitEntry').onclick = () => {
  const entry = current(), input = $('text_en'), cursor = input.selectionStart;
  const head = input.value.slice(0, cursor).trim(), tail = input.value.slice(cursor).trim();
  if (!head || !tail || input.selectionStart !== input.selectionEnd) return toast('请在摘录正文中放置拆分光标');
  if (!confirm('拆分摘录并重新核对两条的来源和译文？')) return;
  let candidate;
  for (let i = 1; !candidate || entries().some(e => e.section_no === candidate); i++) candidate = entry.section_no + '-' + i;
  const next = {...entry, section_no: candidate, text_en: tail, text_zh: '', title_zh: '', source_binding: 'split-review-required'};
  entry.text_en = head;
  entry.text_zh = '';
  entry.source_binding = 'split-review-required';
  entries().splice(selectedEntry + 1, 0, next);
  invalidate(entry);
  invalidate(next);
  chooseEntry(selectedEntry, true);
};
$('mergeEntry').onclick = () => {
  const entry = current(), next = entries()[selectedEntry + 1];
  if (!next || !confirm('合并当前条目与 ' + next.section_no + ' 并重新核对？')) return;
  entry.text_en = [entry.text_en, next.text_en].filter(Boolean).join('\n');
  entry.text_zh = [entry.text_zh, next.text_zh].filter(Boolean).join('\n');
  entry.page = Math.min(entry.page, next.page);
  entry.page_end = Math.max(entry.page_end || entry.page, next.page_end || next.page);
  entry.source_ids = [...new Set([...(entry.source_ids || []), ...(next.source_ids || [])])];
  entry.source_binding = 'merge-review-required';
  entries().splice(selectedEntry + 1, 1);
  invalidate(entry);
  chooseEntry(selectedEntry, true);
};
$('remove').onclick = () => {
  const entry = current();
  if (!entry || !confirm('删除矩阵条目 ' + entry.section_no + '？')) return;
  invalidate(entry);
  entries().splice(selectedEntry, 1);
  selectedEntry = -1;
  editing = false;
  switchMode('matrix');
  renderPageReview();
};
$('confirmSource').onclick = () => {
  const block = selected(), note = $('sourceNote').value.trim();
  if (!block || !note) return toast('请填写核对说明');
  state.data.source_reviews[block.id] = {note, source_sha256: restoration.source_sha256, recorded_at: new Date().toISOString()};
  mark();
  renderSourceHeader();
  renderTree();
};
$('clearSource').onclick = () => {
  if (!selected()) return;
  delete state.data.source_reviews[selectedSource];
  mark();
  renderSourceReview();
  renderSourceHeader();
  renderTree();
};
$('confirmPage').onclick = () => {
  const note = $('pageNote').value.trim();
  if (!note) return toast('请填写复核备注');
  state.data.page_reviews[String(page)] = {
    checked: true, note, source_sha256: restoration.source_sha256,
    recorded_at: new Date().toISOString(),
    excluded_candidates: [...$('candidateDispositions').querySelectorAll('input:checked')].map(input => input.value),
  };
  mark();
  renderPageReview();
};
$('confirmUncheckedPages').onclick = () => {
  const template = $('pageNote').value.trim();
  if (!template) return toast('请先填写复核备注，作为逐页模板');
  const targets = uncheckedPages();
  if (!targets.length) return toast('所有页面均已复核');
  if (!confirm(`将当前备注作为模板写入 ${targets.length} 个未复核页面。请确认已逐页核对原文。`)) return;
  const stamp = new Date().toISOString();
  for (const number of targets) {
    const previous = state.data.page_reviews[String(number)] || {};
    state.data.page_reviews[String(number)] = {
      checked: true,
      note: pageNoteFrom(template, number),
      source_sha256: restoration.source_sha256,
      recorded_at: stamp,
      excluded_candidates: previous.excluded_candidates || [],
    };
  }
  mark();
  renderPageReview();
  toast(`已批量确认 ${targets.length} 页`);
};
$('clearPage').onclick = () => {
  delete state.data.page_reviews[String(page)];
  mark();
  renderPageReview();
};
$('profile').onchange = () => {
  state.data.profile = $('profile').value;
  entries().forEach(entry => { entry.needs_review = true; delete entry.human_review; });
  mark();
  renderEditor();
  renderTree();
};

$('sourceTab').onclick = () => switchMode('source');
$('matrixTab').onclick = () => {
  switchMode('matrix');
  if (entries().length) chooseEntry(Math.max(0, selectedEntry));
};
$('search').oninput = () => state && renderTree();
$('search').onkeydown = event => {
  if (event.key !== 'Enter') return;
  event.preventDefault();
  $('entries').querySelector('.item[data-search-match="true"]')?.click();
};
$('collapse').onclick = () => {
  if (collapsed.size) collapsed.clear();
  else for (const [parent] of children) if (parent) collapsed.add(parent);
  renderTree();
};
for (const button of document.querySelectorAll('[data-filter]')) button.onclick = () => {
  filter = button.dataset.filter;
  for (const item of document.querySelectorAll('[data-filter]')) item.setAttribute('aria-pressed', String(item === button));
  renderTree();
};
$('bilingual').onclick = () => {
  bilingual = !bilingual;
  $('bilingual').setAttribute('aria-pressed', String(bilingual));
  label('bilingual', bilingual ? '隐藏译文' : '显示译文');
  renderDocument();
};
document.addEventListener('keydown', event => {
  if (event.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || '')) {
    event.preventDefault();
    $('search').focus();
  }
});
window.addEventListener('message', onViewerMessage);

async function load() {
  if (busy || (dirty && !confirm('放弃未保存的修改？'))) return;
  busy = true;
  syncControls();
  try {
    const [workspace, source] = await Promise.all([api('/api/state'), api('/api/restoration')]);
    if (workspace.quality.source_sha256 !== source.source_sha256) throw Error('原文版本校验失败');
    state = workspace;
    restoration = source;
    rebuildIndex();
    dirty = false;
    editing = false;
    selectedEntry = -1;
    selectedSource = undefined;
    rememberedSource = undefined;
    label('filename', workspace.name);
    $('profile').value = workspace.data.profile;
    label('revision', '本地版本 r' + workspace.revision);
    summary();
    const initial = restoration.blocks.find(block => block.kind === 'heading') || restoration.blocks[0];
    page = initial ? physicalPage(initial) : 1;
    const pdf = apiUrl('/api/source.pdf');
    $('openPdf').href = pdf;
    if (!$('viewer').getAttribute('src')) {
      $('viewer').src = '/pdf-viewer?' + new URLSearchParams({pdf, embedded: '1', page: String(page)});
    }
    switchMode('source');
    if (initial) chooseSource(initial.id, false); else navigate(1);
  } catch (error) {
    toast(error.message);
  } finally {
    busy = false;
    syncControls();
  }
}

$('reload').onclick = load;
$('save').onclick = async () => {
  if (busy || !state) return;
  busy = true;
  syncControls();
  try {
    state = await api('/api/save', {data: state.data, revision: state.revision});
    dirty = false;
    label('revision', '已保存 r' + state.revision);
    summary();
    renderEditor();
    renderPageReview();
    toast('已保存新 JSON 版本');
  } catch (error) { toast(error.message); }
  finally { busy = false; syncControls(); }
};
$('export').onclick = async () => {
  if (busy || dirty) return;
  busy = true;
  syncControls();
  try {
    const result = await api('/api/export', {revision: state.revision});
    $('agentPanel').open = true;
    label('result', 'Excel 草稿 · ' + result.verdict + '\n' + result.path + '\n质量报告 · ' + result.report);
    $('agentPanel').scrollIntoView({block: 'nearest'});
    toast('已生成 Excel 草稿');
  } catch (error) { toast(error.message); }
  finally { busy = false; syncControls(); }
};
$('copyPrompt').onclick = async () => {
  if (!state) return;
  const prompt = '使用 reqpilot-skill，根据质量报告修复待核对项，保留 PDF 与人工复核边界。\nPDF ' +
    state.source_path + '\n矩阵条目 ' + state.entries_path + '\n原文对象 ' + state.data.restoration.file + '\n' +
    state.quality.errors.concat(state.quality.pending).slice(0, 20).join('\n') +
    '\n把修订保存为新的 entries.json，保持该文件与原 PDF 的 SHA-256 一致。';
  try { await navigator.clipboard.writeText(prompt); toast('任务已复制'); }
  catch { toast('剪贴板不可用，请复制质量详情'); }
};
window.addEventListener('beforeunload', event => {
  if (dirty) { event.preventDefault(); event.returnValue = ''; }
});
if (token) load();
else toast('请从 workbench.py 输出的本地地址打开');
// Adapted from ReqPilotX SplitWorkbench.tsx at 2e31e75c94fe0b343aa397436736a785bdf923cf: two separators,
// width bounds, keyboard arrows/Shift, pointer capture, reset and local preferences.
(function initSplit(){const root=$('workbench'),fallback={left:280,right:480},key='reqpilot-skill:split:v2';let layout={...fallback};try{const saved=JSON.parse(localStorage.getItem(key)||'null');if(saved&&Number.isFinite(saved.left)&&Number.isFinite(saved.right))layout=saved}catch{}const min={left:240,right:280};function commit(next){layout=next;for(const side of ['left','right']){root.style.setProperty('--workbench-'+side,layout[side]+'px');const bar=root.querySelector('[data-side="'+side+'"]');bar.setAttribute('aria-valuemin',min[side]);bar.setAttribute('aria-valuenow',layout[side]);bar.setAttribute('aria-valuemax',Math.max(min[side],root.clientWidth-layout[side==='left'?'right':'left']-402))}try{localStorage.setItem(key,JSON.stringify(layout))}catch{}}function fit(){if(root.clientWidth<=1150)return;let right=Math.max(min.right,Math.min(layout.right,root.clientWidth-min.left-402));let left=Math.max(min.left,Math.min(layout.left,root.clientWidth-right-402));commit({left,right})}function resize(side,n){if(root.clientWidth<=1150)return;let other=side==='left'?'right':'left',max=Math.max(min[side],root.clientWidth-layout[other]-402);commit({...layout,[side]:Math.round(Math.max(min[side],Math.min(max,n)))})}for(const bar of root.querySelectorAll('[data-side]')){const side=bar.dataset.side;bar.addEventListener('pointerdown',e=>{if(root.clientWidth<=1150)return;e.preventDefault();const start=e.clientX,initial=layout[side];bar.setPointerCapture(e.pointerId);function move(m){resize(side,initial+(m.clientX-start)*(side==='left'?1:-1))}function end(){bar.removeEventListener('pointermove',move);bar.removeEventListener('pointerup',end);bar.removeEventListener('pointercancel',end)}bar.addEventListener('pointermove',move);bar.addEventListener('pointerup',end,{once:true});bar.addEventListener('pointercancel',end,{once:true})});bar.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();resize(side,layout[side]+(e.shiftKey?48:16)*(e.key==='ArrowRight'?1:-1)*(side==='left'?1:-1))});bar.addEventListener('dblclick',()=>{layout={...fallback};fit()})}fit();window.addEventListener('resize',fit)})();
