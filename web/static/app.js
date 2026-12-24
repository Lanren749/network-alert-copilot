/* 只读控制台：所有数据来自 /api/analyze，前端不做任何判定或状态改写。 */

const $ = (id) => document.getElementById(id);
let uploaded = null; // { name, document }

function esc(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

const VERDICT_CLASS = {
  ok: 'badge-ok',
  degraded: 'badge-warn',
  conflict: 'badge-info',
  escalate: 'badge-warn',
  unknown: 'badge',
  error: 'badge-bad',
};

const SEVERITY_CLASS = {
  critical: 'badge-bad',
  major: 'badge-warn',
  minor: 'badge',
  warning: 'badge',
};

function verdictBadge(verdict) {
  const cls = VERDICT_CLASS[verdict] || 'badge';
  return `<span class="badge ${cls}">${esc(verdict || '—')}</span>`;
}

function severityBadge(severity) {
  if (!severity) return '<span class="badge">—</span>';
  return `<span class="badge ${SEVERITY_CLASS[severity] || 'badge'}">${esc(severity)}</span>`;
}

function chips(items, emptyText = '—') {
  if (!items || !items.length) return `<span class="muted">${esc(emptyText)}</span>`;
  return items.map((item) => `<span class="chip">${esc(item)}</span>`).join('');
}

function stat(value, label) {
  return `<div class="stat"><b>${esc(value)}</b><span>${esc(label)}</span></div>`;
}

function showError(message) {
  const box = $('error');
  box.textContent = message;
  box.hidden = false;
}

function clearError() {
  $('error').hidden = true;
  $('error').textContent = '';
}

async function loadPolicy() {
  try {
    const res = await fetch('/api/policy');
    if (!res.ok) return;
    const data = await res.json();
    $('footer-meta').textContent = `治理规则：${data.rules[0]}；agent ${data.agents.length} 个，域 ${data.domains.join(' / ')}。`;
  } catch (err) {
    /* 页脚信息取不到不影响主流程 */
  }
}

async function loadBatches() {
  const select = $('batch-select');
  try {
    const res = await fetch('/api/batches');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    select.innerHTML = data.batches
      .map((batch) => {
        const label = `${batch.name} · ${batch.raw_alerts} 条${batch.readable ? '' : ' · 读取失败'}`;
        return `<option value="${esc(batch.name)}"${batch.readable ? '' : ' disabled'}>${esc(label)}</option>`;
      })
      .join('');
    if (data.batches.length) {
      $('source-hint').textContent = `仓库内置 ${data.batches.length} 个批次，默认 ${data.batches[0].name}`;
    }
  } catch (err) {
    showError(`批次列表加载失败：${err.message}`);
  }
}

function onFilePicked(event) {
  const file = event.target.files && event.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    try {
      const doc = JSON.parse(String(reader.result));
      if (!doc || typeof doc !== 'object' || Array.isArray(doc)) {
        throw new Error('顶层必须是 JSON 对象');
      }
      if (!Array.isArray(doc.alerts)) throw new Error('缺少 alerts 数组');
      uploaded = { name: file.name, document: doc };
      const select = $('batch-select');
      Array.from(select.options)
        .filter((option) => option.value === '__upload__')
        .forEach((option) => option.remove());
      const option = document.createElement('option');
      option.value = '__upload__';
      option.textContent = `上传：${file.name} · ${doc.alerts.length} 条`;
      option.selected = true;
      select.add(option);
      $('source-hint').textContent = `将使用上传文件 ${file.name}`;
      clearError();
    } catch (err) {
      uploaded = null;
      showError(`文件解析失败：${err.message}`);
    }
  };
  reader.onerror = () => showError('文件读取失败');
  reader.readAsText(file, 'utf-8');
}

function onBatchChanged() {
  const value = $('batch-select').value;
  const select = $('batch-select');
  if (value !== '__upload__') {
    uploaded = null;
    Array.from(select.options)
      .filter((option) => option.value === '__upload__')
      .forEach((option) => option.remove());
    $('source-hint').textContent = `将使用仓库批次 ${value}`;
  }
}

async function run() {
  clearError();
  const button = $('run-btn');
  const value = $('batch-select').value;
  const body = uploaded && value === '__upload__'
    ? { document: uploaded.document }
    : { batch: value };

  if (!body.batch && !body.document) {
    showError('请先选择一个批次或上传告警 JSON');
    return;
  }

  button.disabled = true;
  const original = button.textContent;
  button.textContent = '运行中…';

  try {
    const res = await fetch('/api/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) {
      showError(`未执行：${data.detail || `HTTP ${res.status}`}`);
      return;
    }
    render(data);
  } catch (err) {
    showError(`请求失败：${err.message}`);
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

function render(payload) {
  const report = payload.report;

  $('report-title').textContent = report.batch_id;
  $('report-window').textContent = `${report.window.start || '—'} ~ ${report.window.end || '—'}`;

  const decision = $('decision-badge');
  decision.textContent = report.decision === 'human' ? '决策：转人工' : '决策：自动';
  decision.className = `badge ${report.decision === 'human' ? 'badge-human' : 'badge-ok'}`;

  $('stats').innerHTML = [
    stat(report.raw_alerts, '原始告警'),
    stat(report.event_count, '事件卡'),
    stat(report.suppressed, '抑制重复'),
    stat(report.unmatched_kept, '未命中保留'),
    stat(report.storm_events, '风暴事件'),
    stat(report.top_severity || '—', '最高严重度'),
  ].join('');

  $('reasons').innerHTML = (report.reasons || []).length
    ? report.reasons.map((reason) => `<li>${esc(reason)}</li>`).join('')
    : '<li class="muted">无，链路内未出现降级、冲突或兜底</li>';

  $('event-count').textContent = `共 ${report.events.length} 张`;
  $('events').innerHTML = report.events.map(renderEvent).join('');

  $('rc-count').textContent = `共 ${report.root_causes.length} 组`;
  $('rootcauses').innerHTML = report.root_causes.length
    ? report.root_causes.map(renderRootCause).join('')
    : '<p class="muted">无根因分组</p>';

  $('cf-count').textContent = `共 ${report.conflicts.length} 条`;
  $('conflicts').innerHTML = report.conflicts.length
    ? report.conflicts.map(renderConflict).join('')
    : '<p class="muted">无未裁定冲突</p>';

  const escalation = report.escalation || {};
  $('level').textContent = escalation.level || '—';
  $('path').innerHTML = chips(escalation.path, '—');
  $('notify').innerHTML = chips(escalation.notify, '—');
  $('notice').textContent = report.notice_draft || '（无草稿，见留痕缺口）';

  renderReview(report.review || {});
  renderTrace(report.trace || []);

  $('raw').textContent = JSON.stringify(report, null, 2);
  $('report').hidden = false;
  $('empty').hidden = true;
  $('footer-meta').textContent =
    `来源 ${payload.source.name} · 链路耗时 ${payload.elapsed_ms}ms · 完成于 ${payload.finished_at} · 处置门槛 ${report.action_gate}`;
}

function renderEvent(event) {
  const storm = event.storm ? '<span class="badge badge-warn">⛈ 风暴</span>' : '';
  const judgements = (event.judgements || [])
    .map(
      (j) => `
      <div class="judgement">
        <div class="judgement-head">
          <span class="mono">${esc(j.agent || '（无专业域）')}</span>
          ${verdictBadge(j.verdict)}
          <span class="muted">conf ${esc(j.confidence)}</span>
        </div>
        <p>${esc(j.conclusion || '—')}</p>
      </div>`
    )
    .join('');

  return `
    <div class="event${event.storm ? ' storm' : ''}">
      <div class="event-head">
        <span class="event-id">${esc(event.event_id)}</span>
        ${severityBadge(event.severity)}
        ${storm}
        <span class="badge">${esc(event.domain)}</span>
      </div>
      <div class="event-sub">
        ${esc(event.ne)} · ${esc(event.alert_count)} 条告警 · 规则 ${chips(event.rules)}
      </div>
      ${judgements || '<div class="judgement"><p class="muted">无域结论</p></div>'}
    </div>`;
}

function renderRootCause(group) {
  const cross = group.cross_domain ? '<span class="badge badge-info">跨域</span>' : '';
  return `
    <div class="rc">
      <div class="rc-head">
        <span class="rc-id">${esc(group.group_id)}</span>
        ${cross}
        <span class="badge">${esc((group.domain_span || []).join(' + '))}</span>
        <span class="muted">conf ${esc(group.confidence)}</span>
      </div>
      <p>${esc(group.conclusion)}</p>
      <div class="rc-meta">事件 ${esc((group.event_ids || []).join('、'))} · 网元 ${esc((group.nodes || []).join('、'))}</div>
      ${(group.basis || []).map((item) => `<div class="rc-meta">依据：${esc(item)}</div>`).join('')}
    </div>`;
}

function renderConflict(conflict) {
  return `
    <div class="cf">
      <div class="rc-head">
        <span class="rc-id">${esc(conflict.conflict_id)}</span>
        <span class="badge badge-human">${esc(conflict.decision === 'human' ? '待人工会诊' : conflict.decision)}</span>
        <span class="muted">时间差 ${esc(conflict.time_delta_s)}s</span>
      </div>
      <p>${esc(conflict.reason)}</p>
      <div class="cf-meta">事件 ${esc((conflict.event_ids || []).join('、'))} · 涉及 ${esc((conflict.agents || []).join(' / '))}</div>
    </div>`;
}

function renderReview(review) {
  const ratio = review.compression_ratio;
  const breaches = review.sla_breaches || [];
  $('review-stats').innerHTML = [
    stat(ratio == null ? '—' : `${Math.round(ratio * 100)}%`, '压缩率（事件卡/原始）'),
    stat(breaches.length ? `${breaches.length} 项` : '0 项', 'SLA 未达标'),
    stat((review.gaps || []).length, '留痕缺口'),
    stat((review.timeline || []).length, '时间线节点'),
  ].join('');

  $('sla-note').textContent = review.verdict_note || '—';

  $('timeline').innerHTML = (review.timeline || [])
    .map(
      (row) => `
      <li>
        <span class="at">${esc(row.at || '时间缺失')}</span><br />
        ${esc(row.what)} <span class="by">· ${esc(row.by)}</span>
      </li>`
    )
    .join('') || '<li class="muted">无时间线</li>';

  $('gaps').innerHTML = (review.gaps || []).length
    ? review.gaps.map((gap) => `<li>${esc(gap)}</li>`).join('')
    : '<li class="muted">无缺口</li>';
}

function renderTrace(trace) {
  $('trace-count').textContent = `共 ${trace.length} 步`;
  $('trace').querySelector('tbody').innerHTML = trace
    .map((row) => {
      const human = row.requires_human;
      const cls = row.verdict === 'error' ? 'error-row' : human ? 'human-row' : '';
      return `
        <tr class="${cls}">
          <td>${esc(row.step)}</td>
          <td>${esc(row.layer)}</td>
          <td class="mono">${esc(row.agent)}</td>
          <td class="muted">${esc(row.owner)}</td>
          <td class="mono">${esc(row.scope)}</td>
          <td>${verdictBadge(row.verdict)}${row.error ? `<div class="muted">${esc(row.error)}</div>` : ''}</td>
          <td>${esc(row.confidence)}</td>
          <td>${esc(row.latency_ms)}ms</td>
          <td>${human ? '<span class="badge badge-human">人工</span>' : '<span class="muted">—</span>'}</td>
        </tr>`;
    })
    .join('');
}

document.addEventListener('DOMContentLoaded', () => {
  loadBatches();
  loadPolicy();
  $('run-btn').addEventListener('click', run);
  $('file-input').addEventListener('change', onFilePicked);
  $('batch-select').addEventListener('change', onBatchChanged);
});
