"use strict";
(() => {
  // Quoted commas, doubled quotes and embedded newlines occur in research exports.
  function csv(source) {
    const rows = [];
    let row = [], field = "", quoted = false, closed = false;
    const input = source.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n") + "\n";
    for (let i=0; i<input.length; i++) {
      const c = input[i];
      if (quoted) {
        if (c !== '"') field += c;
        else if (input[i+1] === '"') { field += '"'; i++; }
        else { quoted = false; closed = true; }
      } else if (c === "," || c === "\n") {
        row.push(field.trim());
        closed = false;
        field = "";
        if (c === "\n") {
          if (row.length > 1 || row[0]) rows.push(row);
          row = [];
        }
      } else if (closed || (c === '"' && field)) throw Error("Invalid CSV quoting.");
      else if (c === '"') quoted = true;
      else field += c;
    }
    if (quoted) throw Error("Unclosed CSV field.");
    return rows;
  }

  function parse(source) {
    const [headers,...rows] = csv(source);
    const numbers = ["fee_bp","cagr","benchmark_cagr","drawdown","benchmark_loss",
                     "volatility","turnover","gaps","peer_gaps"];
    const columns = ["model","name","benchmark","start","end","menu","case",...numbers];
    if (!rows.length || new Set(headers).size !== headers.length || columns.some(k=>!headers.includes(k)))
      throw Error("Choose a research leaderboard with the required summary and exit fields.");
    const groups = new Map();
    const dateOK = s => /^\d{4}-\d{2}-\d{2}$/.test(s) && Number.isFinite(Date.parse(s)) &&
                         new Date(s).toISOString().slice(0,10) === s;
    for (const fields of rows) {
      const r = Object.fromEntries(headers.map((k,i)=>[k,fields[i]]));
      if (fields.length !== headers.length || columns.some(k=>!r[k])) throw Error("Incomplete comparison.");
      if (!dateOK(r.start) || !dateOK(r.end) || r.end <= r.start || r.end > "2020-12-31")
        throw Error("Use ordered dates ending by December 31, 2020.");
      for (const k of numbers) {
        if (!/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(r[k]) || !Number.isFinite(+r[k]))
          throw Error("Invalid summary metric.");
        r[k] = Number(r[k]);
      }
      if (Math.min(r.drawdown,r.benchmark_loss,r.volatility,r.turnover,r.fee_bp) < 0 ||
          Math.max(r.drawdown,r.benchmark_loss) > 1 || Math.min(r.cagr,r.benchmark_cagr)<-1 ||
          [r.gaps,r.peer_gaps].some(n=>!Number.isSafeInteger(n) || n<0))
        throw Error("Invalid return, risk, cost or gap count.");
      r.delta = r.cagr - r.benchmark_cagr;
      if("excess" in r && (!r.excess || !Number.isFinite(+r.excess) || Math.abs(+r.excess-r.delta)>1e-8))
        throw Error("Reported excess return differs from the two CAGR fields.");
      const key = JSON.stringify([r.start,r.end,r.menu,r.case,r.fee_bp]);
      if (!groups.has(key)) groups.set(key,new Map());
      if (groups.get(key).has(r.model)) throw Error("Repeated model in a group.");
      groups.get(key).set(r.model,r);
    }
    return {groups, count:rows.length};
  }

  globalThis.mountLeaderboard = root => {
    root.innerHTML = `<h2>Research leaderboard</h2>
      <label>Open a research summary CSV<input type="file" id="leaderFile" accept=".csv"></label>
      <p id="leaderStatus" role="status">Choose LEADERBOARD.csv. Data stays in this tab. Discovery ends in 2020.</p>
      <div id="leaderView" hidden>
        <label>Period, universe, exit case and cost<select id="leaderGroup"></select></label>
        <p id="leaderWarning" class="callout" hidden></p>
        <div class="scroll"><table><thead><tr>
          <th>Strategy</th><th>Benchmark</th><th>CAGR</th><th>Benchmark CAGR</th><th>Gap</th>
          <th>Strategy exit gaps</th><th>Benchmark exit gaps</th><th>Drawdown</th>
          <th>Benchmark drawdown</th><th>Volatility</th><th>Turnover</th>
        </tr></thead><tbody id="leaderRows"></tbody></table></div>
        <small>Imported estimates ordered by CAGR difference in percentage points against each named benchmark. Benchmarks may vary within a group. Exit gaps show unresolved exits on each side.</small>
      </div>`;
    const get = id => root.querySelector("#"+id);
    const file = get("leaderFile"), view = get("leaderView"), status = get("leaderStatus");
    const select = get("leaderGroup"), body = get("leaderRows"), warning = get("leaderWarning");
    const pct = n => (100*n).toFixed(2)+"%";
    let revision = 0;
    file.onchange = async () => {
      const id = ++revision, chosen = file.files[0];
      view.hidden = true;
      select.onchange = null;
      select.replaceChildren();
      body.replaceChildren();
      status.textContent = "";
      if (!chosen) return;
      try {
        if (chosen.size > 2000000) throw Error("Choose a CSV smaller than 2 MB.");
        const text = await chosen.text();
        if (revision !== id) return;
        const {groups,count} = parse(text);
        for (const key of [...groups.keys()].sort()) {
          const [start,end,menu,scenario,fee] = JSON.parse(key);
          select.add(new Option(start+" – "+end+" · "+menu+" · "+scenario+" · "+fee+" bp",key));
        }
        function render() {
          const rows = [...groups.get(select.value).values()].sort((a,b)=>b.delta-a.delta);
          const gaps = rows.filter(r=>r.gaps || r.peer_gaps).length;
          warning.hidden = gaps===0;
          warning.textContent = gaps+" of "+rows.length+" comparisons have unresolved exits. Check the exit case before interpreting differences.";
          body.replaceChildren();
          for (const r of rows) {
            const tr = body.insertRow();
            for (const v of [r.name,r.benchmark,pct(r.cagr),pct(r.benchmark_cagr),
                (r.delta*100).toFixed(2)+" pp",r.gaps,r.peer_gaps,pct(-r.drawdown),
                pct(-r.benchmark_loss),pct(r.volatility),pct(r.turnover)])
              tr.insertCell().textContent = v;
          }
        }
        select.onchange = render;
        render();
        status.textContent = count+" imported comparisons · "+groups.size+" matched groups";
        view.hidden = false;
      } catch (error) {
        if (id===revision) status.textContent = error.message;
      }
    };
  };
})();
