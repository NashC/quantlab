"use strict";
// Read the same saved summaries as the cards. The renderer resolves ties and
// recoveries at ledger precision before converting the chart paths to floats.
function metricDetails(key, benchmark) {
  const growth = key === 'cagr';
  const days = (stamp(dates[last]) - stamp(dates[0])) / 86400000;
  const pair = [0, benchmark];
  const signedValue = i => {
    const saved = metrics.portfolios[i][key];
    return saved == null ? null : (growth ? 1 : -1) * saved;
  };
  const gap = pair.some(i => signedValue(i) == null)
    ? NA : pp(signedValue(0) - signedValue(benchmark));

  function observations(i) {
    const portfolio = metrics.portfolios[i];
    if (growth) return [
      ['Initial cash', -1, metrics.starting_cash_usd],
      ['Final close', last, portfolio.ending_wealth_usd]
    ];
    const source = data.drawdownSources?.[i];
    if (!source) return [];
    return [
      ['Peak', source.peak, source.peakUSD],
      ['Trough', source.trough, source.troughUSD],
      ['Recovery', source.recovery, source.recoveryUSD]
    ];
  }

  function path(i) {
    const rows = observations(i);
    const missing = +metrics.portfolios[i][key] === 0
      ? 'No decline below a prior high.' : 'Source rows unavailable.';
    const body = rows.length ? '<dl>' + rows.map(([role, index, amount]) => {
      const mark = index === -1 ? (growth ? 'Before fees' : 'Initial cash')
        : index === null ? 'Unrecovered' : dateLabel(dates[index]);
      const value = index === null ? 'At final close' : usd(amount);
      const label = index == null || index < 0 ? `<span>${mark}</span>`
        : `<button data-close="${index}" aria-label="Inspect ${names[i]} ${role.toLowerCase()} on ${mark} in Timeline">${mark}</button>`;
      return `<dt>${role}</dt><dd>${label}<span>${value}</span></dd>`;
    }).join('') + '</dl>' : `<p>${missing}</p>`;
    return `<div data-path="${i}">
      <h3><span>${dot(i)}</span><strong>${pct(signedValue(i))}</strong></h3>${body}
    </div>`;
  }

  // Keep decimal strings intact in the audit trail, including sub-cent fees.
  const sourceRows = pair.map(i => {
    const portfolio = metrics.portfolios[i];
    const marks = observations(i).filter(([, index]) => index != null && index >= 0)
      .map(([role, index, amount]) =>
        `<dt>${role} · ${esc(dates[index])}</dt><dd><code>${esc(amount)}</code></dd>`).join('');
    return `<b>${esc(portfolio.portfolio)}</b><dl>${marks}
      <dt>${key} · metrics.json fraction</dt><dd><code>${esc(portfolio[key] ?? NA)}</code></dd></dl>`;
  }).join('');

  const definition = growth
    ? 'Compound annual growth rate after fees, including entry costs.'
    : 'The deepest drop from each portfolio’s own high, including initial cash. A smaller loss is better.';
  const formula = growth
    ? `(Final wealth ÷ initial cash)<sup>365.25 / ${fmt(days,0)}</sup> − 1`
    : 'Trough wealth ÷ peak wealth − 1';
  const interpretation = growth
    ? `${fmt(days,0)} calendar days from first fill to final close.` +
      (last > 252 && !data.sessionBreaks?.length ? ' The small chart shows trailing 252-session returns.' : '')
    : 'Ties use the first deepest trough and the latest preceding peak. Recovery is the first close back at or above that peak. The small chart shows daily drawdowns.';
  return `<div class="metric-trace" data-metric="${key}">
    <div class="sub">Full scoring period · ${period}</div>
    <p>${definition}</p>
    <div class="metric-formula">${formula}</div>
    ${pair.map(path).join('')}
    <div class="metric-difference"><span>${names[0]} minus ${names[benchmark]}</span><b class="metric-gap">${gap}</b></div>
    <p>Select a date to pin that close in Timeline. Use Restore range to return to your prior chart dates and pin.</p>
    <p>Gap in percentage points (pp), calculated before rounding. ${interpretation}</p>
    <details>
      <summary>Saved inputs · USD</summary>
      <p><b>metrics.json</b> · <code>starting_cash_usd = ${esc(metrics.starting_cash_usd)}</code>${growth ? '' : ' Drawdown is saved as a positive loss and displayed with a minus sign.'}</p>
      <p><b>ledger.csv</b> · <code>wealth_after_fees_usd</code> by portfolio and session.</p>
      ${sourceRows}
    </details>
  </div>`;
}
