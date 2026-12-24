"use strict";
(() => {
  const names = {
    Date:["date","as of","as of date","trade date","run date","transaction date"],
    symbol:["symbol","ticker","security symbol","ticker symbol"],
    value:["market value","current value","market value usd","market value $","market value ($)"],
    event:["action","activity","type","transaction type","event","activity type"],
    amount:["amount","amount ($)","amount usd","net amount","net amount ($)"]
  };
  const normalize = s => s.toLowerCase().replace(/[_\s]+/g," ").trim();
  const events = new Map(Object.entries({
    value:"value", "closing value":"value", "account value":"value", "ending balance":"value",
    deposit:"deposit", contribution:"deposit", withdrawal:"withdrawal",
    buy:"buy", bought:"buy", sell:"sell", sold:"sell", dividend:"dividend",
    "cash dividend":"dividend", fee:"fee", commission:"fee"
  }));

  function read(source) {
    const rows=[];
    let row=[], field="", quoted=false, closed=false;
    for (const c of source.replace(/^\uFEFF/,"").replace(/\r\n?/g,"\n")+"\n") {
      if (quoted) {
        if (c==='"') { quoted=false; closed=true; }
        else field+=c;
      } else if (c===',' || c==='\n') {
        row.push(field.trim());
        field=""; closed=false;
        if (row.length>200) throw Error("Limit the export to 200 columns.");
        if (c==='\n') {
          if (row.length>1 || row[0]) rows.push(row);
          row=[];
        }
      } else if (c==='"' && (closed || !field)) {
        if (closed) field+='"';
        quoted=true; closed=false;
      } else if (closed || c==='"') throw Error("Check CSV quotation marks.");
      else field+=c;
    }
    if (quoted) throw Error("Unclosed CSV quote.");
    if (rows.length<2 || rows.length>10001) throw Error("Include a header and 1–10,000 rows.");
    const header=rows[0].map(normalize);
    if (header.some(h=>!h) || new Set(header).size!==header.length ||
        rows.some(r=>r.length!==header.length)) throw Error("Use distinct headers and consistent column counts.");
    for (const [i,h] of header.entries()) {
      if (["account","account name","account number","account #","account id","account no"].includes(h)) {
        const ids=new Set(rows.slice(1).map(r=>r[i]));
        if(ids.size!==1 || ids.has("")) throw Error("Use one account with a consistent identifier.");
      }
    }
    return rows;
  }

  function date(raw) {
    const us=/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(raw);
    const iso=us ? us[3]+"-"+us[1].padStart(2,"0")+"-"+us[2].padStart(2,"0") : raw;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(iso) || !Number.isFinite(Date.parse(iso)) ||
        new Date(iso).toISOString().slice(0,10)!==iso) throw Error("Use YYYY-MM-DD or US M/D/YYYY.");
    return iso;
  }

  // Aggregate repeated daily activities exactly before passing decimal text to the ledger.
  function units(raw,key) {
    const debit=raw.startsWith("(") && raw.endsWith(")");
    const match=/^([+-]?)(?:USD\s*|\$)?(\d{1,15}|\d{1,3}(?:,\d{3}){1,4})(?:\.(\d{1,8}))?$/i
      .exec(debit ? raw.slice(1,-1).trim() : raw);
    if (!match || (debit && match[1])) throw Error("Check the USD amount and separators.");
    if ((debit || match[1]==="-") && !["withdrawal","buy","fee"].includes(key))
      throw Error("Unexpected negative amount.");
    const n=BigInt(match[2].replaceAll(",","")+(match[3]||"").padEnd(8,"0"));
    if (!n) throw Error("Zero amounts are unsupported.");
    return n;
  }
  function decimal(n) {
    return n.toString().padStart(9,"0").replace(/(\d{8})$/,".$1").replace(/0+$/,"").replace(/\.$/,"");
  }

  globalThis.mountBroker = function(root,onHoldings,onAccount) {
    root.innerHTML=[
      "<h2>Map a brokerage export</h2>",
      "<p>Use a single USD account, one header and no totals. Files stay in this tab. Confirm each column before applying.</p>",
      '<label>Export type<select id="brokerMode"><option value="holdings">Positions</option><option value="account">Account activity and valuations</option></select></label>',
      '<label>Broker CSV<input id="brokerFile" type="file" accept=".csv" autocomplete="off"></label>',
      '<label>Date column<select id="brokerDate"></select></label>',
      '<label>Snapshot date if missing<input type="date" id="brokerAsOf"></label>',
      '<label><span id="brokerKeyLabel"></span><select id="brokerKey"></select></label>',
      '<label>USD amount<select id="brokerAmount"></select></label>',
      '<p id="brokerHelp"></p>',
      '<button type="button" id="brokerApply" disabled>Apply mapping</button>',
      '<button type="button" id="brokerClear">Clear source file</button>',
      '<p role="status" id="brokerStatus"></p>'
    ].join("");
    const get=id=>root.querySelector("#broker"+id);
    const status=get("Status"), input=get("File"), manual=get("AsOf");
    const account=()=>get("Mode").value==="account";
    let rows=[], version=0;
    function update() {
      manual.parentNode.hidden=account() || !!get("Date").value;
      status.textContent=rows.length ? (rows.length-1)+" rows. Confirm dates use YYYY-MM-DD or US M/D/YYYY." : "";
    }
    function map() {
      const ledger=account();
      get("KeyLabel").textContent=ledger ? "Activity type" : "Ticker";
      get("Help").textContent=ledger ?
        "Start with a closing value alone. Include a closing value after every deposit or withdrawal and on the last day. Buys, sells, dividends and fees are internal. Repeated daily activities are summed. Only buys, withdrawals and fees can use negative amounts." :
        "Use one positive market value per ticker, including CASH for cash.";
      for (const [id,kind] of [["Date","Date"],["Key",ledger?"event":"symbol"],["Amount",ledger?"amount":"value"]]) {
        const control=get(id);
        control.replaceChildren(new Option(id==="Date" && !ledger ? "Use snapshot date" : "Choose column",""));
        const matches=[];
        (rows[0]||[]).forEach((title,i)=>{
          control.add(new Option(title,String(i)));
          if (names[kind].includes(normalize(title))) matches.push(i);
        });
        if (matches.length===1) control.value=String(matches[0]);
      }
      get("Apply").disabled=!rows.length;
      update();
    }
    function clear() { version++; rows=[]; input.value=""; manual.value=""; map(); }
    get("Clear").onclick=clear;
    get("Mode").onchange=map;
    for (const id of ["Date","Key","Amount","AsOf"]) get(id).onchange=update;
    input.onchange=async()=>{
      const file=input.files[0], token=++version;
      rows=[]; manual.value=""; map();
      if (!file) return;
      try {
        if (file.size>2_000_000) throw Error("Choose a CSV up to 2 MB.");
        const text=await file.text();
        if (token!==version) return;
        rows=read(text);
        map();
      } catch(e) { if (token===version) status.textContent=e.message; }
    };
    get("Apply").onclick=async()=>{
      const token=version;
      try {
        const ledger=account(), totals=new Map();
        const columns=["Date","Key","Amount"].map(id=>get(id).value);
        const [d,k,a]=columns;
        if (!k || !a || (!d && (ledger || !manual.value)) || new Set(columns).size!==3)
          throw Error("Choose distinct columns and a date.");
        const currency=rows[0].map(normalize).flatMap((h,i)=>["currency","currency code","currency symbol","local currency","base currency","settlement currency"].includes(h)?[i]:[]);
        let first;
        for (let i=1;i<rows.length;i++) {
          const row=rows[i];
          try {
            if (currency.some(c=>row[c].toUpperCase()!=="USD")) throw Error("Only USD is supported.");
            const day=date(d ? row[d] : manual.value);
            first??=day;
            if (!ledger && day!==first) throw Error("Use a single snapshot date.");
            const key=ledger ? events.get(normalize(row[k])) : row[k].toUpperCase();
            if (!key || !/^[A-Z0-9][A-Z0-9.-]{0,29}$/i.test(key))
              throw Error(ledger ? "Unsupported event. Use value, deposit, withdrawal, buy, sell, dividend or fee." : "Invalid ticker.");
            const id=day+","+key;
            if (totals.has(id) && (!ledger || key==="value")) throw Error("Duplicate position or closing value.");
            totals.set(id,(totals.get(id)||0n)+units(row[a],ledger?key:null));
          } catch(e) { throw Error("Record "+(i+1)+". "+e.message); }
        }
        const lines=[ledger?"date,type,amount":"as_of,symbol,market_value"];
        for (const id of [...totals.keys()].sort()) lines.push(id+","+decimal(totals.get(id)));
        const error=await (ledger?onAccount:onHoldings)(lines.join("\n"));
        if(token!==version)return;
        if(typeof error==="string")throw Error(error);
        status.textContent=(rows.length-1)+" rows mapped. Check the "+(ledger?"account":"holdings")+" result below.";
      } catch(e) { status.textContent=e.message; }
    };
    map();
  };
})();
