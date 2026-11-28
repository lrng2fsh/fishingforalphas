const byId = id => document.getElementById(id);
const dollars = new Intl.NumberFormat('en-US', {style: 'currency', currency: 'USD'});
const decimal = new Intl.NumberFormat('en-US', {maximumFractionDigits: 4});
const exchangeTime = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit', hour12: false
});
let runs = [];
let current = null;
let pending = false;
let reopening = false;

function item(tag, value) {
  const element = document.createElement(tag);
  element.textContent = value;
  return element;
}

function drawChart(points, kind, trades) {
  const chart = byId('chart');
  chart.replaceChildren();
  const isOrb = kind === 'orb';
  const percent = kind === 'crypto_event';
  const timed = isOrb || kind === 'orb_replay' || kind === 'holdout' || percent;
  const dateLabel = value => new Date(value).toISOString().slice(0, 10);
  const xValues = points.map(([x]) => timed ? Date.parse(x) : Number(x));
  const yValues = points.map(([, y]) => Number(y));
  const xMin = xValues[0], xMax = xValues.at(-1);
  const yMin = Math.min(...yValues), yMax = Math.max(...yValues);
  const xPos = x => 86 + (x - xMin) / (xMax - xMin || 1) * 650;
  const yPos = y => 220 - (y - yMin) / (yMax - yMin || 1) * 192;
  function svg(tag, attrs, title) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.entries(attrs).forEach(([name, value]) => node.setAttribute(name, value));
    if (title) node.textContent = title;
    chart.append(node);
    return node;
  }
  for (let tick = 0; tick <= 4; tick++) {
    const value = yMin + (yMax - yMin) * tick / 4;
    const y = 220 - tick * 48;
    svg('line', {x1: 86, x2: 736, y1: y, y2: y, class: 'grid'});
    svg('text', {x: 80, y: y + 4, 'text-anchor': 'end'}, decimal.format(value));
  }
  for (const ratio of [0, .25, .5, .75, 1]) {
    const x = xMin + ratio * (xMax - xMin);
    svg('text', {x: xPos(x), y: 245, 'text-anchor': 'middle'},
        isOrb ? exchangeTime.format(x) : (timed ? dateLabel(x) : decimal.format(x)));
  }
  svg('polyline', {class: 'series', points: xValues.map((x, i) =>
    [xPos(x), yPos(yValues[i])].join(',')).join(' ')});
  for (const trade of trades) {
    for (const side of ['entry', 'exit']) {
      const marker = svg('circle', {class: 'fill', r: 5, cx: xPos(Date.parse(trade[side + '_at'])),
        cy: yPos(trade[side + '_price'])});
      const title = document.createElementNS('http://www.w3.org/2000/svg', 'title');
      title.textContent = side + ' at ' + dollars.format(trade[side + '_price']);
      marker.append(title);
    }
  }
  const cursor = svg('circle', {class: 'selected', r: 5});
  const inspect = byId('inspect');
  inspect.max = points.length - 1;
  inspect.value = 0;
  inspect.oninput = () => {
    const index = Number(inspect.value);
    const [x, y] = points[index];
    cursor.setAttribute('cx', xPos(xValues[index]));
    cursor.setAttribute('cy', yPos(yValues[index]));
    byId('point').textContent = (isOrb ? exchangeTime.format(Date.parse(x)) + ' ET' :
      (timed ? dateLabel(x) + ' UTC' : (kind === 'exposure' ? 'Strike ' : 'Spot ') + dollars.format(x))) + ' · ' + (percent ? decimal.format(y) + '%' : dollars.format(y));
  };
  inspect.oninput();
}

const exchangeDateTime = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York', month: 'short', day: 'numeric', year: 'numeric',
  hour: '2-digit', minute: '2-digit', hour12: false
});

function renderTrades(trades, multipleSessions = false) {
  const formatTime = multipleSessions ? exchangeDateTime : exchangeTime;
  const target = byId('trade-table');
  target.replaceChildren();
  if (!trades.length) {
    target.append(item('p', multipleSessions ? 'No qualifying breakouts in the supplied sessions.' : 'No qualifying breakout in this session.'));
    return;
  }
  const table = document.createElement('table');
  const head = table.createTHead().insertRow();
  for (const label of ['Entry (ET)', 'Entry price', 'Exit (ET)', 'Exit price', 'Fees', 'P/L']) {
    head.append(item('th', label));
  }
  const body = table.createTBody();
  for (const trade of trades) {
    const row = body.insertRow();
    for (const value of [formatTime.format(Date.parse(trade.entry_at)), dollars.format(trade.entry_price),
      formatTime.format(Date.parse(trade.exit_at)), dollars.format(trade.exit_price),
      dollars.format(trade.fees), dollars.format(trade.pnl)]) row.append(item('td', value));
  }
  target.append(table);
}

function renderEarnings(observations) {
  const target = byId('earnings-table');
  if (!observations.length) {
    target.replaceChildren(item('p', 'No events in this input.'));
    return;
  }
  const table = document.createElement('table');
  const head = table.createTHead().insertRow();
  for (const label of ['Symbol', 'Event', 'Entry IV', 'Exit IV', 'IV change (points)', 'Status']) {
    head.append(item('th', label));
  }
  const body = table.createTBody();
  const iv = value => value === undefined ? '—' : decimal.format(value * 100) + '%';
  for (const event of observations) {
    const row = body.insertRow();
    for (const value of [event.symbol, event.event_id, iv(event.entry_iv), iv(event.exit_iv),
      event.iv_change_points === undefined ? '—' : decimal.format(event.iv_change_points),
      event.status.replaceAll('_', ' ')]) row.append(item('td', value));
  }
  target.replaceChildren(table);
}

function stepTitle(step) {
  const title = step.result?.title || step.tool + ' (' + step.status + ')';
  if (step.result && ['orb', 'orb_replay'].includes(step.plan.kind)) {
    return title + ' · ' + step.plan.range_minutes + ' min, ' + step.plan.fee_bps + ' bps per side';
  }
  return title;
}

function select(run, stepNumber = 1) {
  current = run;
  byId('result').hidden = false;
  const steps = run.plan.kind === 'research' ? run.result.steps : [run];
  const picker = byId('research-step');
  picker.hidden = byId('step-label').hidden = run.plan.kind !== 'research';
  picker.replaceChildren(...steps.map((step, index) => item('option', (index + 1) + '. ' + stepTitle(step))));
  picker.onchange = () => renderResult(run, steps[picker.selectedIndex]);
  picker.selectedIndex = stepNumber - 1;
  renderModelProvenance(run.result.model_provenance);
  picker.onchange();
  renderHistory();
}

byId('download-run').onclick = () => {
  const blob = new Blob([JSON.stringify(current, null, 2) + '\n'], {type: 'application/json'});
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'fishingforalphas-' + current.id + '.json';
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
};

function renderModelProvenance(receipt) {
  byId('model-provenance').hidden = !receipt;
  if (!receipt) return;
  const rows = [
    ['Provider host', receipt.provider_host], ['Requested model', receipt.requested_model],
    ['Reported model', receipt.reported_model], ['Model fingerprint', receipt.system_fingerprint],
    ['Response format', receipt.response_format]
  ];
  if (receipt.usage) {
    rows.push(['Prompt tokens', receipt.usage.prompt_tokens], ['Completion tokens', receipt.usage.completion_tokens],
      ['Total tokens', receipt.usage.total_tokens]);
  } else {
    rows.push(['Token usage', 'Unavailable from provider']);
  }
  byId('model-fields').replaceChildren(...rows.filter(([, value]) => value != null).map(([label, value]) => {
    const row = document.createElement('tr');
    const header = item('th', label);
    header.scope = 'row';
    row.append(header, item('td', value));
    return row;
  }));
}

function renderPayoffInputs(plan) {
  const legs = plan?.kind === 'payoff' ? plan.legs : null;
  byId('payoff-inputs').hidden = !legs?.length;
  if (!legs?.length) return;
  byId('payoff-terms').textContent = plan.multiplier + ' shares per contract · USD ' +
    plan.fee_per_contract + ' entry fee per contract';
  byId('payoff-legs').replaceChildren(...legs.map(([right, quantity, strike, premium]) => {
    const row = document.createElement('tr');
    const header = item('th', (quantity > 0 ? 'Long ' : 'Short ') + right);
    header.scope = 'row';
    row.append(header, item('td', Math.abs(quantity)), item('td', strike), item('td', premium));
    return row;
  }));
}

function renderHoldoutHistory(evidence) {
  const summary = byId('holdout-history');
  const history = evidence?.evaluation_history;
  summary.hidden = !evidence;
  byId('holdout-overlaps').hidden = !history?.overlaps.length;
  if (!evidence) return;
  if (!history) {
    summary.textContent = 'This saved holdout has no recorded date-reuse check.';
    return;
  }
  const verdict = {
    no_recorded_overlap: 'No matching dates in other saved Coinbase daily studies.',
    shared_in_plan: 'Other steps in this plan use these dates. Independent validation requires fresh dates.',
    previously_inspected: 'Previously inspected dates. A new out-of-sample claim requires fresh dates.'
  };
  summary.textContent = 'Holdout ' + history.start + ' to ' + history.end_exclusive +
    ' (exclusive, UTC) · ' + verdict[history.status];
  const roles = {training: 'Training', holdout: 'Holdout', event_study: 'Event study'};
  byId('more-overlaps').hidden = !history.more_overlaps;
  byId('overlap-rows').replaceChildren(...history.overlaps.map(match => {
    const row = document.createElement('tr');
    const cell = document.createElement('td');
    const label = match.run_id === current.id ? 'This run' : 'Run ' + match.run_id.slice(0, 8);
    const button = item('button', label + ' · step ' + match.step);
    button.type = 'button';
    button.onclick = () => reopenRun(match.run_id, match.step);
    cell.append(button);
    row.append(item('td', match.start), item('td', match.end_exclusive), item('td', roles[match.use]), cell);
    return row;
  }));
}

function renderCandidateValidation(evidence) {
  const validation = evidence?.candidate_validation;
  byId('candidate-validation').hidden = !validation;
  if (!validation) return;
  const formatPercent = value => (value * 100).toFixed(2) + '%';
  byId('candidate-verdict').textContent = (validation.passed ? 'Selected candidate passed the after-cost screen' :
    'No candidate passed') + ' · Holdout return versus buy and hold: ' +
    (validation.excess_return * 100).toFixed(2) + " percentage points";
  byId('candidate-reasons').replaceChildren(...validation.reasons.map(reason => item('li', reason)));
  byId('candidate-objective').textContent = validation.selection_objective + ' ' +
    validation.candidate_count + ' tested on training data. Only the selected window was evaluated on the holdout.';
  byId('candidate-scores').replaceChildren(...evidence.training_scores.map(score => {
    const row = document.createElement('tr');
    row.append(item('th', score.window + ' days'), item('td', formatPercent(score.return)),
      item('td', formatPercent(score.max_drawdown)),
      item('td', score.window === evidence.selected_window ? 'Yes' : '—'));
    return row;
  }));
}

function renderHoldoutFees(rows) {
  byId('holdout-fees').hidden = !rows?.length;
  const labels = {no_fees: 'No fees', requested_fees: 'Requested fees', double_fees: 'Double fees'};
  const percent = value => (value * 100).toFixed(2) + '%';
  byId('holdout-fee-rows').replaceChildren(...(rows || []).map(row => {
    const tr = document.createElement('tr');
    const label = item('th', labels[row.scenario] || row.scenario);
    label.scope = 'row';
    tr.append(label, item('td', decimal.format(row.fee_bps_per_side)));
    if (row.unavailable) {
      const reason = item('td', row.unavailable);
      reason.colSpan = 2;
      tr.append(reason);
    } else {
      tr.append(item('td', percent(row.return)), item('td', percent(row.max_drawdown)));
    }
    return tr;
  }));
}

function renderParentComparison(run, comparison) {
  byId('parent-comparison').hidden = !comparison;
  if (!comparison) return;
  const openParent = byId('open-parent-step');
  openParent.textContent = 'Open parent step ' + run.parent_step;
  openParent.onclick = () => reopenRun(run.parent_id, run.parent_step);
  const rows = [];
  let summary;
  if (comparison.status === 'different_tool') {
    summary = 'Parent tool ' + comparison.before + ' · current tool ' + comparison.after + '.';
  } else if (comparison.status === 'unavailable') {
    summary = 'Resolved inputs are available for completed steps. Parent step ' + comparison.before +
      ' · current step ' + comparison.after + '.';
  } else {
    const labels = {fee_bps: 'Fee per side (bps)', range_minutes: 'Opening range (minutes)'};
    for (const change of comparison.arguments) rows.push([labels[change.field] || change.field, change]);
    for (const change of comparison.source_hashes) rows.push([change.field, change]);
    summary = rows.length ? 'Compared with parent step ' + run.parent_step + '.' :
      'Resolved inputs and recorded source hashes match the selected parent step.';
  }
  const display = value => value === undefined ? 'Not present' :
    (typeof value === 'string' ? value : JSON.stringify(value));
  byId('comparison-summary').textContent = summary;
  byId('input-differences').hidden = !rows.length;
  byId('comparison-rows').replaceChildren(...rows.map(([label, change]) => {
    const row = document.createElement('tr');
    row.append(item('th', label), item('td', display(change.before)), item('td', display(change.after)));
    return row;
  }));
}

function renderResult(run, step) {
  const {result, plan} = step;
  const context = byId('followup-context');
  context.hidden = false;
  context.textContent = 'Following up on step ' + (byId('research-step').selectedIndex + 1) + ' · ' + stepTitle(step);
  renderParentComparison(run, step.parent_comparison);
  renderHoldoutHistory(plan?.kind === 'holdout' ? result?.evidence : null);
  renderPayoffInputs(result ? plan : null);
  renderCandidateValidation(plan?.kind === 'holdout' ? result?.evidence : null);
  renderHoldoutFees(plan?.kind === 'holdout' ? result?.evidence.holdout_fee_sensitivity : null);
  byId('metrics').hidden = !result;
  if (!result) {
    byId('result-title').textContent = step.status === 'blocked' ? 'Step blocked' : 'Step failed';
    byId('coverage').textContent = step.error;
    for (const id of ['result-chart', 'trades', 'earnings-observations', 'document-excerpt']) byId(id).hidden = true;
    byId('notes').replaceChildren();
    byId('evidence').textContent = JSON.stringify({run_id: run.id, plan: run.plan, step}, null, 2);
    return;
  }
  const orb = plan.kind === 'orb';
  const orbReplay = plan.kind === 'orb_replay';
  const holdout = plan.kind === 'holdout';
  const exposure = plan.kind === 'exposure';
  const scenario = plan.kind === 'scenario';
  const earnings = plan.kind === 'earnings';
  const comparison = plan.kind === 'comparison';
  const documentExcerpt = plan.kind === 'document';
  byId('metrics').hidden = documentExcerpt;
  const eventStudy = plan.kind === 'crypto_event';
  byId('result-title').textContent = result.title;
  byId('coverage').textContent = orb ?
    result.coverage.date + ' · ' + result.coverage.regular_minutes + ' one-minute bars · New York time' :
    (holdout ? result.coverage.start + ' to ' + result.coverage.end_exclusive + ' (exclusive) · ' +
      result.coverage.days + ' daily bars · Coinbase Exchange' : (plan.illustrative === true || result.title.startsWith('Example') ? 'Illustrative scenario · USD' : 'User-supplied premiums · USD'));
  if (orbReplay) {
    const dates = result.evidence.session_end_equity;
    const first = dates[0].session_close.slice(0, 10);
    const last = dates.at(-1).session_close.slice(0, 10);
    byId('coverage').textContent = (first === last ? first : first + ' to ' + last) +
      ' UTC · ' + dates.length + ' sessions · ' + plan.interval_minutes + '-minute bars · ' + plan.source;
  }
  if (exposure) {
    byId('coverage').textContent = result.evidence.as_of + ' · ' +
      result.evidence.contract_count + ' contracts · ' + result.evidence.source;
  }
  if (earnings) byId('coverage').textContent = plan.iv_series + ' · ' + plan.iv_source;
  if (comparison) byId('coverage').textContent = '';
  if (documentExcerpt) byId('coverage').textContent = 'Lines ' + plan.first_line + '–' +
    plan.last_line + ' of ' + result.evidence.line_count +
    (result.source?.commit ? ' · GitHub commit ' + result.source.commit.slice(0, 12) : '');
  byId('document-excerpt').hidden = !documentExcerpt;
  if (documentExcerpt) {
    const lines = byId('document-lines');
    lines.start = plan.first_line;
    lines.replaceChildren(...result.evidence.excerpt.map(row => item('li', row.text)));
  }
  if (eventStudy) byId('coverage').textContent = result.coverage.start + ' to ' +
    result.coverage.end_exclusive + ' (exclusive) · ' + result.coverage.days + ' UTC daily bars · Coinbase Exchange';
  byId('result-chart').hidden = earnings || comparison || documentExcerpt || (eventStudy && !result.chart.length);
  byId('earnings-observations').hidden = !earnings;
  if (scenario) byId('coverage').textContent = plan.valuation_date + ' · Spot ' + dollars.format(plan.spot);
  byId('trades').hidden = !(orb || orbReplay);
  const e = result.evidence;
  const metrics = (orb || orbReplay) ? [
    ['Net P/L', dollars.format(e.ending_cash - e.initial_cash)],
    ['Trades', e.trades.length], ['Opening range', plan.range_minutes + ' min'],
    ['Fees per side', plan.fee_bps + ' bps'],
    ...(orbReplay ? [['Session-end drawdown', (e.session_end_max_drawdown * 100).toFixed(2) + '%']] : [])
  ] : holdout ? [
    ['Holdout return', (e.holdout.return * 100).toFixed(2) + '%'],
    ['Holdout drawdown', (e.holdout.max_drawdown * 100).toFixed(2) + '%'],
    ['Buy and hold', (e.holdout_buy_and_hold_return * 100).toFixed(2) + '%'],
    ['Selected window', e.selected_window + ' days'], ['Holdout bars', e.holdout_bar_count]
  ] : exposure ? [
    ['Gamma / 1% spot', dollars.format(e.exposures.gamma_dollars_per_1pct_spot)],
    ['Vanna / IV point', dollars.format(e.exposures.vanna_delta_dollars_per_iv_point)],
    ['Charm / elapsed day', dollars.format(e.exposures.charm_delta_dollars_per_elapsed_day)],
    ['Call centroid', e.oi_centroids.call === null ? 'Unavailable' : decimal.format(e.oi_centroids.call)],
    ['Put centroid', e.oi_centroids.put === null ? 'Unavailable' : decimal.format(e.oi_centroids.put)],
    ['Centroid gap', e.centroid_gap === null ? 'Unavailable' : decimal.format(e.centroid_gap)],
    ['Convergence', e.within_convergence_threshold === null ? 'Unavailable' :
      (e.within_convergence_threshold ? 'Within threshold' : 'Above threshold')]
  ] : scenario ? [
    ['Modeled P/L', dollars.format(e.pnl)], ['Position mark', dollars.format(e.mark)],
    ...[['Delta', 'delta'], ['Gamma', 'gamma'], ['Theta / day', 'theta_per_day'],
      ['Vega / IV point', 'vega_per_point']].map(([label, key]) =>
      [label, e.greeks[key] === null ? 'Unavailable' : decimal.format(e.greeks[key])])
  ] : earnings ? [
    ['Events measured', e.coverage.measured || 0],
    ['Events skipped', e.observations.length - (e.coverage.measured || 0)],
    ['Median IV change (points)', e.median_iv_change_points === null ? 'Unavailable' :
      decimal.format(e.median_iv_change_points)],
    ['IV increased', e.fraction_iv_increased === null ? 'Unavailable' :
      (100 * e.fraction_iv_increased).toFixed(1) + '%']
  ] : eventStudy ? [
    ...[['Event', e.events], ['Baseline', e.baseline]].flatMap(([label, group]) => [
      [label + ' entry dates', group.count],
      [label + ' mean return', group.mean === null ? 'Unavailable' : decimal.format(group.mean * 100) + '%'],
      [label + ' return standard deviation', group.sample_stddev === null ? 'Unavailable' :
        decimal.format(group.sample_stddev * 100) + '%']
    ]), ['Publications outside usable coverage', e.unmeasured_publications]
  ] : documentExcerpt ? [] : comparison ? [
    [e.left_label, decimal.format(e.left)], [e.right_label, decimal.format(e.right)],
    ['Change', decimal.format(e.change)]
  ] : [['Entry cash flow', dollars.format(e.entry_cash_flow)],
       ['Maximum P/L', e.maximum_pnl === null ? 'Unbounded' : dollars.format(e.maximum_pnl)],
       ['Minimum P/L', e.minimum_pnl === null ? 'Unbounded' : dollars.format(e.minimum_pnl)],
       ['Breakeven', e.breakeven_prices.map(p => dollars.format(p)).join(', ') || 'None']];
  byId('metrics').replaceChildren(...metrics.map(([key, value]) => {
    const group = document.createElement('div');
    group.append(item('dt', key), item('dd', value));
    return group;
  }));
  byId('chart-title').textContent = orb ? 'Minute closes by bar start · USD (markers show simulated fills)' :
    (holdout ? 'Holdout equity by candle start · USD' : 'Expiration P/L by underlying price · USD');
  if (orbReplay) byId('chart-title').textContent = 'Session-end equity · USD';
  if (eventStudy) byId('chart-title').textContent = 'Event return by UTC entry date · %';
  if (scenario) byId('chart-title').textContent = 'Modeled P/L by underlying price · USD';
  const series = byId('exposure-series');
  series.hidden = byId('exposure-series-label').hidden = !exposure;
  if (earnings) {
    renderEarnings(e.observations);
  } else if (exposure) {
    series.selectedIndex = 0;
    series.onchange = () => {
      byId('chart-title').textContent = series.selectedOptions[0].textContent + ' by strike · USD';
      drawChart(e.strike_exposures.map(row => [row.strike, row[series.value]]), plan.kind, []);
    };
    series.onchange();
  } else if (!comparison && !documentExcerpt && (!eventStudy || result.chart.length)) {
    drawChart(result.chart, plan.kind, orb ? e.trades : []);
  }
  if (orb || orbReplay) renderTrades(e.trades, orbReplay);
  byId('notes').replaceChildren(...result.notes.map(note => item('li', note)));
  const {chart, ...evidence} = result;
  byId('evidence').textContent = JSON.stringify({run_id: run.id, parent_id: run.parent_id,
    plan: run.plan, step: plan, result: evidence}, null, 2);
}

function renderHistory() {
  byId('history-empty').hidden = runs.length > 0;
  byId('history').replaceChildren(...runs.map(run => {
    const entry = document.createElement('li');
    const button = item('button', run.prompt);
    button.setAttribute('aria-current', String(run.id === current?.id));
    button.onclick = () => { select(run); byId('status').textContent = ''; };
    entry.append(button);
    return entry;
  }));
}

async function submitRun(event, path, requestBody, onSaved) {
  event.preventDefault();
  if (pending) return;
  const submit = event.submitter || event.currentTarget.querySelector('[type=submit]');
  pending = true;
  submit.disabled = true;
  byId('status').textContent = 'Running research…';
  try {
    const response = await fetch(path, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(await requestBody())
    });
    const run = await response.json();
    if (!response.ok) throw new Error(run.error || 'Run failed.');
    runs = [run, ...runs].slice(0, 30);
    select(run);
    onSaved?.();
    byId('status').textContent = run.result.status === 'partial' ? 'Partial research run saved.' :
      (run.result.status === 'failed' ? 'Research failed. Step details were saved.' : 'Research run saved.');
  } catch (error) {
    byId('status').textContent = error.message;
  } finally {
    pending = false;
    submit.disabled = false;
  }
}

async function reopenRun(id, stepNumber = 1) {
  const status = byId('reopen-status');
  const button = byId('reopen-run').querySelector('[type=submit]');
  if (button.disabled) return;
  const previous = current;
  reopening = true;
  button.disabled = true;
  status.textContent = 'Loading saved run…';
  try {
    const response = await fetch('/runs/' + encodeURIComponent(id));
    const run = await response.json();
    if (!response.ok) throw new Error(run.error || 'Saved run could not be loaded.');
    if (current !== previous) {
      status.textContent = 'Selection changed while loading. Reopen the run again to view it.';
      return;
    }
    select(run, stepNumber);
    status.textContent = 'Saved run reopened.';
  } catch (error) {
    status.textContent = error.message;
  } finally {
    reopening = false;
    button.disabled = false;
  }
}

byId('reopen-run').onsubmit = event => {
  event.preventDefault();
  return reopenRun(byId('saved-run-id').value.toLowerCase());
};

byId('composer').onsubmit = event => submitRun(event, '/runs', async () => {
  const files = [...byId('research-files').files];
  if (files.length > 6 || files.reduce((sum, file) => sum + file.size, 0) > 1024 * 1024) {
    throw new Error('Attach up to six files with a combined size of at most 1 MiB.');
  }
  if (new Set(files.map(file => file.name)).size !== files.length) {
    throw new Error('Each attachment needs a unique filename.');
  }
  return {prompt: byId('prompt').value, parent_id: current?.id,
    parent_step: current ? byId('research-step').selectedIndex + 1 : undefined,
    attachments: Object.fromEntries(await Promise.all(files.map(async file => [file.name, await file.text()])))};
}, () => { byId('prompt').value = ''; });

byId('chain-form').onsubmit = event => {
  const form = new FormData(event.currentTarget);
  return submitRun(event, '/runs/exposure', async () => {
    const file = form.get('chain');
    if (file.size > 1024 * 1024) throw new Error('Select a chain CSV no larger than 1 MiB.');
    return {
      underlying: form.get('underlying'), source: form.get('source'),
      as_of: form.get('as_of'), expiry_limit: form.get('expiry_limit'), spot: Number(form.get('spot')), positioning: form.get('positioning'),
      convergence_threshold: form.get('convergence_threshold') === '' ? null :
        Number(form.get('convergence_threshold')), chain_csv: await file.text()
    };
  });
};

byId('scenario-form').onsubmit = event => {
  const form = new FormData(event.currentTarget);
  return submitRun(event, '/runs/scenario', () => {
    const legs = byId('scenario-legs').value.trim().split(/\r?\n/).map(line => {
      const fields = line.split(',').map(value => value.trim());
      if (fields.length !== 6 || fields.some(value => !value)) {
        throw new Error('Enter all six comma-separated values for each leg.');
      }
      const [right, quantity, strike, premium, expiration, volatility] = fields;
      return [right.toLowerCase(), Number(quantity), strike, premium, expiration, Number(volatility) / 100];
    });
    return {
      valuation_date: form.get('valuation_date'), spot: Number(form.get('spot')),
      rate: Number(form.get('rate')) / 100, dividend_yield: Number(form.get('dividend_yield')) / 100,
      volatility_shift: Number(form.get('volatility_shift')) / 100, legs
    };
  });
};

byId('earnings-form').onsubmit = event => {
  const form = new FormData(event.currentTarget);
  return submitRun(event, '/runs/earnings', async () => {
    const fileFields = ['events_csv', 'iv_csv', 'sessions_csv'];
    const files = fileFields.map(name => form.get(name));
    if (files.reduce((size, file) => size + file.size, 0) > 1024 * 1024) {
      throw new Error('Select CSVs with a combined size of at most 1 MiB.');
    }
    const csv = await Promise.all(files.map(file => file.text()));
    return {
      ...Object.fromEntries(fileFields.map((name, index) => [name, csv[index]])),
      event_source: form.get('event_source'), iv_source: form.get('iv_source'),
      iv_series: form.get('iv_series'), entry_sessions: Number(form.get('entry_sessions')),
      exit_sessions: Number(form.get('exit_sessions')),
      max_snapshot_age_minutes: Number(form.get('max_snapshot_age_minutes'))
    };
  });
};

fetch('/runs').then(response => {
  if (!response.ok) throw new Error('History could not be loaded.');
  return response.json();
}).then(history => {
  const existing = new Set(runs.map(run => run.id));
  runs = [...runs, ...history.filter(run => !existing.has(run.id))].slice(0, 30);
  if (runs.length && !current && !reopening) select(runs[0]);
  else renderHistory();
}).catch(error => { byId('status').textContent = error.message; });
