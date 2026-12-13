"use strict";

// Read the four saved diagnostic terms. Only bridge the rounding introduced
// when converting the archived decimal strings to JavaScript numbers.
function waterfallModel(attribution, ending, benchmark) {
  const decimal = x => {
    if (typeof x === 'number') return x;
    const valid = typeof x === 'string' && /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(x);
    return valid ? Number(x) : NaN;
  };
  const keys = ['less_equity','timing','trading_costs','relative_log_growth'];
  const values = keys.map(key=>decimal(attribution?.[key]));
  const balances = [decimal(ending),decimal(benchmark)];
  if (!values.every(Number.isFinite) || !balances.every(x=>Number.isFinite(x) && x>0))
    return {error:'The saved contributions or ending balances are missing or invalid.'};

  const [exposure,timing,costs,net] = values;
  const ratio = balances[0]/balances[1];
  const sum = exposure + timing + costs;
  const tolerance = scale => 8 * Number.EPSILON * Math.max(1,scale);
  if (!Number.isFinite(sum) || Math.abs(sum-net)>tolerance(Math.max(...values.map(Math.abs))) ||
      !(ratio>0 && Number.isFinite(ratio)) || Math.abs(Math.log(ratio)-net)>tolerance(Math.abs(net)))
    return {error:'The saved steps, net log difference and ending balances do not reconcile.'};

  // Include interim extremes even when the final result is close to zero.
  // The last component lands on the saved total. The total starts at zero.
  const starts = [0, exposure, exposure+timing, 0];
  const ends = [exposure, exposure+timing, net, net];
  const lo = Math.min(0,...ends), hi = Math.max(0,...ends);
  const position = x => hi===lo ? 50 : 100*((x-lo)/(hi-lo));
  const labels = ['Lower SPY exposure','Timing','Extra trading costs','Net log difference'];
  const rows = keys.map((key,i)=>({
    key, label:labels[i], value:values[i], start:position(starts[i]), end:position(ends[i])
  }));
  return {rows, zero:position(0), ratio, relative:Math.expm1(net)};
}

function endingComparison(ratio,relative) {
  return `<p class="result">Ending wealth ÷ SPY wealth <b class="wf-ratio">${fmt(ratio,4)}×</b></p>
    <p class="result">Wealth ratio minus one <b class="wf-relative">${pct(relative,2,true)}</b></p>`;
}

function attributionWaterfall() {
  // Some historical runs predate diagnostics. Their verified ledger still
  // supports a direct balance comparison, without reconstructing any steps.
  if (!diag) {
    const ratio=trend.ending_wealth_usd / spy.ending_wealth_usd;
    return `<article id="endingComparison">
      ${bar('Ending wealth vs SPY')}
      ${note('Full scoring period · '+period+' · Net balances in USD')}
      <p class="result">${names[0]} <b>${usd(trend.ending_wealth_usd)}</b></p>
      <p class="result">SPY <b>${usd(spy.ending_wealth_usd)}</b></p>
      ${endingComparison(ratio,ratio-1)}
    </article>`;
  }
  const model = waterfallModel(diag?.attribution,trend.ending_wealth_usd,spy.ending_wealth_usd);
  const heading = bar('Sources of growth vs SPY','<span class="sub">Exploratory · Full run</span>');
  if (model.error)
    return `<article id="attribution">${heading}${note('Attribution unavailable. '+model.error)}</article>`;

  const rows = model.rows.map(({key,label,value,start,end})=>{
    const tone = value>0 ? 'good' : value<0 ? 'bad' : 'muted';
    const style = `--start:${start}%;--left:${Math.min(start,end)}%;--width:${Math.abs(end-start)}%;--end:${end}%`;
    return `<tr data-effect="${key}">
      <th scope="row">${label}</th>
      <td aria-hidden="true" class="wf-path ${tone}" style="${style}"><i></i></td>
      <td class="wf-value">${signed(value)}${fmt(100*value)}</td>
    </tr>`;
  }).join('');
  return `<article id="attribution">
    ${heading}
    ${note('The three steps add up before rounding. Net log points equal 100 × the natural log of the ending wealth ratio.')}
    <table aria-label="Cumulative log growth versus SPY" style="--zero:${model.zero}%">
      <thead><tr><th scope="col">Source</th><th aria-hidden="true" class="wf-axis"><span>0</span></th><th scope="col">Log points</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    ${endingComparison(model.ratio,model.relative)}
    <details class="wf-inputs">
      <summary>Saved inputs and calculation</summary>
      <p>diagnostics.json · Natural log contributions before scaling by 100</p>
      <dl>${model.rows.map(({label,key})=>`<dt>${label}</dt><dd><code>${esc(diag.attribution[key])}</code></dd>`).join('')}</dl>
      <p>metrics.json · Ending wealth after fees in USD</p>
      <dl><dt>Strategy</dt><dd><code>${esc(trend.ending_wealth_usd)}</code></dd>
      <dt>SPY</dt><dd><code>${esc(spy.ending_wealth_usd)}</code></dd></dl>
      <p>Exposure + timing + trading costs = ln(strategy wealth ÷ SPY wealth). The ledger check allows an absolute difference of 10<sup>−35</sup> in log units.</p>
    </details>
    ${note('Exposure uses the average SPY weight. Timing shows how changes in that weight lined up with SPY returns relative to BIL. This hindsight analysis cannot establish predictive skill.')}
  </article>`;
}
