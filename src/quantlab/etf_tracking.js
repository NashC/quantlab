"use strict";
(() => {
  const kinds = ["value","deposit","withdrawal","buy","sell","dividend","fee"];
  const pct = n => (100*n).toFixed(2)+"%";

  function readLedger(csv) {
    const lines = csv.trim().split(/\r\n?|\n/);
    const fields = line => line.split(",").map(v=>v.trim().replace(/^"([^"]*)"$/, "$1").trim());
    if (fields(lines[0]).join(",")!=="date,type,amount") throw Error("Use the header date,type,amount.");
    const ledger = new Map();
    for (let i=1;i<lines.length;i++) {
      const cols = fields(lines[i]);
      const [day,type,raw] = cols;
      const key = type?.toLowerCase();
      if (cols.length!==3 || !/^\d{4}-\d{2}-\d{2}$/.test(day) ||
          !Number.isFinite(Date.parse(day)) || new Date(day).toISOString().slice(0,10)!==day)
        throw Error("Check the three fields and date on line "+(i+1)+".");
      const amount = Number(raw);
      if (!kinds.includes(key) || !/^\d+(?:\.\d+)?$/.test(raw) || !Number.isFinite(amount) || amount<=0)
        throw Error("Use a supported event and positive amount on line "+(i+1)+".");
      if (!ledger.has(day)) ledger.set(day,{day});
      const row = ledger.get(day);
      if (Object.hasOwn(row,key)) throw Error("Combine each event type into one daily total on "+day+".");
      row[key] = amount;
    }
    const days = [...ledger.keys()].sort().map(k=>ledger.get(k));
    if (days.length<2 || !days[0].value || !days.at(-1).value)
      throw Error("Include a closing value on the first and last dates, at least one day apart.");
    if (Object.keys(days[0]).length!==2) throw Error("Start with a value alone, before any events.");
    return days;
  }

  function calculate(days) {
    const opening=days[0].value,rows=[];
    let prev=days[0],wealth=1,peak=1,loss=0,fees=0,flows=0,activity=0;
    let intervalFee=0,intervalTrades=0,income=0;
    for (const d of days.slice(1)) {
      intervalFee+=d.fee||0;
      intervalTrades+=(d.buy||0)+(d.sell||0);
      income+=d.dividend||0;
      if (!d.value) {
        if(d.deposit || d.withdrawal) throw Error("Missing post-flow closing value on "+d.day+".");
        continue;
      }
      const flow=(d.deposit||0)-(d.withdrawal||0);
      const before=d.value-flow;
      if (!(before>0)) throw Error("Check flow timing and the pre-flow balance on "+d.day+".");
      // Post-flow closes become the next interval's invested capital.
      const factor=before/prev.value;
      wealth*=factor;
      peak=Math.max(peak,wealth);
      loss=Math.max(loss,1-wealth/peak);
      fees+=intervalFee;
      flows+=flow;
      activity+=intervalTrades;
      const metrics=[flow/opening,intervalTrades/opening,income/opening,intervalFee/opening,factor-1,wealth-1];
      if (!(wealth>0) || !metrics.every(v=>Number.isFinite(100*v)))
        throw Error("Values exceed the supported range.");
      rows.push({day:d.day,metrics});
      intervalFee=intervalTrades=income=0;
      prev=d;
    }
    const net=(prev.value-opening-flows)/opening;
    const span=(Date.parse(prev.day)-Date.parse(days[0].day))/86400000;
    const longest=Math.max(...rows.map((r,i)=>(Date.parse(r.day)-Date.parse(i?rows[i-1].day:days[0].day))/86400000));
    if (![net,flows/opening,fees/opening,activity/opening].every(v=>Number.isFinite(100*v)))
      throw Error("Totals exceed the supported range.");
    return {rows,span,longest,overview:{longest,start:days[0].day,end:prev.day,twr:wealth-1,drawdown:loss},summary:days[0].day+" – "+prev.day+" · Time-weighted return "+pct(wealth-1)+
      " · Largest observed drawdown "+pct(-loss)+" · Investment gain / opening value "+pct(net)+
      " · Net deposits / opening value "+pct(flows/opening)+" · Reported fees / opening value "+
      (fees?pct(fees/opening):"unknown")};
  }

  globalThis.mountTracking = (root,onChange=()=>{}) => {
    root.innerHTML = `<h2>Historical account performance</h2>
      <p>Import account values and transactions in one currency. Personal records are independent of strategy discovery and never enter the backtest. The CSV stays in this tab. This uses recorded values and depends on complete cash flows.</p>
      <p><a id="trackingTemplate" download="example-account.csv">Download example CSV</a> · Header <code>date,type,amount</code></p>
      <details><summary>How to prepare the file</summary>
      <p>Start with a closing value alone. Use YYYY-MM-DD and one positive daily total per type. Use value for the whole account including cash. Include the last close and every deposit or withdrawal date. Assume deposits and withdrawals happen after market moves and are included in that closing value.</p>
      <p>Other types are buy, sell, dividend and fee. These are internal totals already reflected in values. Fees are never deducted twice. Omitted transactions cannot be detected. Use only accounts with positive balances.</p></details>
      <label>Account history CSV<input type="file" accept=".csv" id="trackingFile" autocomplete="off"></label>
      <button type="button" id="trackingClear" disabled>Clear account history</button>
      <p id="trackingStatus" role="status"></p>
      <div id="trackingView" hidden><p class="callout" id="trackingSummary"></p>
      <small>Intervals run between supplied closes. Flows and activity are percentages of opening account value. Blank transaction types count as zero reported activity. Sparse values can miss drawdowns.</small>
      <div class="scroll" style="max-height:360px"><table><thead><tr><th>Through</th><th>Net deposits</th><th>Buys + sells</th><th>Dividends</th><th>Fees</th><th>Interval return</th><th>Linked return</th></tr></thead><tbody id="trackingRows"></tbody></table></div></div>`;
    const el=k=>root.querySelector("#tracking"+k);
    const input=el("File"),clear=el("Clear"),status=el("Status"),summary=el("Summary"),rows=el("Rows"),view=el("View");
    el("Template").href="data:text/csv;charset=utf-8,"+encodeURIComponent(
      "date,type,amount\r\n2020-01-02,value,1000\r\n2020-01-03,buy,800\r\n2020-01-31,deposit,100\r\n2020-01-31,value,1150\r\n2020-02-28,fee,1\r\n2020-02-28,value,1149\r\n");
    let revision=0;
    function reset(){
      revision++;
      input.value="";
      onChange(null);
      clear.disabled=true;
      view.hidden=true;
      summary.textContent=status.textContent="";
      rows.replaceChildren();
    }
    clear.onclick=reset;
    input.onchange=()=>read(input.files[0]);
    async function read(file){
      reset();
      if(!file)return;
      const id=revision;
      clear.disabled=false;
      status.textContent="Reading account history…";
      try{
        if(file.size>2000000)throw Error("Use a CSV smaller than 2 MB.");
        const text=await file.text();
        if(id!==revision)return;
        const result=calculate(readLedger(text));
        summary.textContent=result.summary;
        onChange(result.overview);
        for(const r of result.rows){
          const tr=rows.insertRow();
          for(const v of [r.day,...r.metrics.map(pct)])tr.insertCell().textContent=v;
        }
        status.textContent=result.rows.length+" valuation intervals over "+result.span+" days. Longest gap "+result.longest+" days. External flows removed from returns.";
        view.hidden=false;
      }catch(e){
        if(id===revision)return status.textContent=e.message;
      }
    }
    return csv=>read(new Blob([csv]));
  };
})();
