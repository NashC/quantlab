"use strict";
(() => {
  // Only three scalar fields. Quoting a field is fine, embedded commas are not.
  function parse(source) {
    const lines = source.trim().split(/\r\n?|\n/);
    const cells = line => line.split(",").map(field => field.trim().replace(/^"([^"]*)"$/, "$1").trim());
    if (cells(lines[0]).join(",") !== "as_of,symbol,market_value")
      throw Error("Use the header as_of,symbol,market_value.");
    if (lines.length < 2 || lines.length > 10001)
      throw Error("Choose a snapshot with 1 to 10,000 holdings.");
    const positions = new Map();
    let date, total = 0;
    for (const [i,line] of lines.entries()) {
      if (!i) continue;
      const fields = cells(line);
      const [day,code,amount] = fields;
      if (fields.length !== 3) throw Error("Expected three fields on line "+(i+1)+".");
      if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || !Number.isFinite(Date.parse(day)) ||
          new Date(day).toISOString().slice(0,10) !== day || (date && date !== day))
        throw Error("Use one valid YYYY-MM-DD date for all holdings.");
      date = day;
      const symbol = code.toUpperCase();
      if (!/^[A-Z0-9][A-Z0-9.-]{0,29}$/.test(symbol) || positions.has(symbol))
        throw Error("Use one row per ticker, including CASH. Check line "+(i+1)+".");
      const value = Number(amount);
      if (!/^\d+(?:\.\d+)?$/.test(amount) || !(value > 0) || !Number.isFinite(value))
        throw Error("Use positive decimal values without separators on line "+(i+1)+".");
      positions.set(symbol,value);
      total += value;
    }
    if (!Number.isFinite(total)) throw Error("Combined value exceeds the numeric range.");
    const sorted = [...positions].sort(([a,x],[b,y]) => y-x || a.localeCompare(b));
    const entries = sorted.map(([symbol,value]) => [symbol,value/total]);
    if (!Number.isFinite(total) || entries.some(([,w]) => !(w>0)))
      throw Error("Values are outside the supported numeric range.");
    return {as_of:date, weights:Object.fromEntries(entries), entries};
  }

  globalThis.mountHoldings = function mountHoldings(root,onChange) {
    root.innerHTML = `
      <h2>Holdings snapshot</h2>
      <p>Use one date and one currency. Include cash as CASH. Use one positive value per ticker.</p>
      <label>Open holdings CSV<input type="file" id="holdingsFile" accept=".csv" autocomplete="off"></label>
      <small>Header <code>as_of,symbol,market_value</code> · Example <code>2020-12-31,SPY,1250.50</code></small>
      <p>Only weights are shown. The file stays in this tab. Replaying a snapshot does not measure realized returns.</p>
      <button type="button" id="holdingsClear" disabled>Clear holdings</button>
      <p id="holdingsStatus" role="status"></p>
      <div id="holdingsView" hidden>
        <p class="callout" id="holdingsSummary"></p>
        <p><small>Concentration uses invested weights excluding cash. Effective holdings equal the reciprocal of the sum of squared invested weights. This ignores overlap between funds.</small></p>
        <div class="scroll"><table><thead><tr><th>Symbol</th><th>Portfolio weight</th></tr></thead><tbody id="holdingsRows"></tbody></table></div>
      </div>`;
    const get = id => root.querySelector("#holdings"+id);
    const input = get("File"), clear = get("Clear"), status = get("Status");
    const view = get("View"), rows = get("Rows"), summary = get("Summary");
    const pct = w => (100*w).toFixed(2)+"%";
    let version = 0;
    function reset() {
      version++;
      input.value = "";
      clear.disabled = true;
      view.hidden = true;
      rows.replaceChildren();
      status.textContent = summary.textContent = "";
      onChange(null);
    }
    clear.onclick = reset;
    input.onchange = async () => {
      const file = input.files[0];
      reset();
      if (!file) return;
      const request = version;
      clear.disabled = false;
      status.textContent = "Reading snapshot…";
      try {
        if (file.size > 1000000) throw Error("Choose a CSV of at most 1 MB.");
        const source = await file.text();
        if (version !== request) return;
        const {as_of, weights, entries} = parse(source);
        const invested = entries.filter(([s]) => s !== "CASH");
        const total = invested.reduce((sum,[,w]) => sum+w,0);
        const share = invested.map(([,w]) => w/total);
        summary.textContent = "Cash "+pct(weights.CASH || 0)+" · "+(total
          ? "Largest share of invested assets "+invested[0][0]+" "+pct(share[0])+
            " · Top five "+pct(share.slice(0,5).reduce((a,b) => a+b,0))+
            " · Effective holdings "+(1/share.reduce((sum,w) => sum+w*w,0)).toFixed(2)
          : "No invested positions");
        for (const [symbol,w] of entries) {
          const row = rows.insertRow();
          row.insertCell().textContent = symbol;
          row.insertCell().textContent = pct(w);
        }
        view.hidden = false;
        status.textContent = as_of+" · "+invested.length+" invested positions";
        onChange({as_of,weights});
      } catch (error) {
        if (version !== request) return;
        reset();
        status.textContent = error.message;
      }
    };
  };
})();
