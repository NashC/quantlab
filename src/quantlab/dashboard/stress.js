"use strict";
(() => {
  const el = id => document.getElementById(id);
  const data = JSON.parse(el("stress-data").textContent);
  const names = {parity:"Risk parity", minimum:"Minimum variance", equal:"Equal weight", passive:"80/20 SPY/BIL"};
  const symbols = ["SPY", "IEF", "BIL"], colors = ["spy", "mix", "amber"];
  const scenarios = {...data.scenarios, walk:{title:"Walk-forward", description:
    "Each refit uses 252 earlier returns. Targets fill at the next close. Extra delays apply only to later trades."}};
  const val = id => el(id).value;
  const pct = (x, digits=2) => (100*x).toFixed(digits).replace(/^-0\.00$/, "0.00")+"%";
  const usd = x => x.toLocaleString("en-US", {style:"currency", currency:"USD"});
  const pp = x => Math.abs(x*100)<.005 ? "0.00 pp" : (x > 0 ? "+" : "")+(x*100).toFixed(2)+" pp";
  const row = (label, value) => `<div class="row"><span>${label}</span><b>${value}</b></div>`;
  const table = (title, headers, rows) => `<table aria-label="${title}"><thead><tr>${headers.map(h =>
    `<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>${rows.map(cells =>
    `<tr>${cells.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  const end = p => p.wealth.at(-1);
  const total = p => end(p)/data.cash-1;
  const recovery = p => p.trough === null ? "No loss" :
    p.recovery === null ? "Open" : (p.recovery-p.trough)+" sessions";
  const net = p => p.wealth.map(x => x/data.cash-1);
  function underwater(p) {
    let peak = +data.cash;
    return p.wealth.map(x => x/(peak=Math.max(peak,x))-1);
  }

  let current = "equity_crash", chart;
  const date = index => current === "walk" ? data.dates[index] : "Session "+index;
  function path(method, key=current, cost=val("cost"), delay=val("delay")) {
    const id = key==="walk" ? key : key+val("speed");
    return data.paths[[id,key==="walk" ? 63 : val("step"),method,cost,delay].join("/")];
  }
  function points(values, x, y) {
    return values.map((v,i) => x(i).toFixed(2)+","+y(v).toFixed(2)).join(" ");
  }

  for (const [key, scenario] of Object.entries(scenarios)) {
    const button = document.createElement("button");
    button.id = key;
    button.addEventListener("click", () => { current=key; render(); });
    button.innerHTML = `<b>${scenario.title}</b><svg aria-hidden="true" viewBox="0 0 240 32" preserveAspectRatio="none"></svg><small></small>`;
    el("scenarios").append(button);
  }
  function choices() {
    const samples = Object.keys(scenarios).map(k => path(val("method"), k));
    const scale = Math.max(...samples.map(p => -p.loss));
    Object.keys(scenarios).forEach((key,i) => {
      const button = el(key), p = samples[i];
      button.setAttribute("aria-pressed", String(current===key));
      button.querySelector("small").textContent = pct(p.loss)+" drawdown";
      button.querySelector("svg").innerHTML = `<polyline fill="none" stroke="currentColor" stroke-width="1.7"
        vector-effect="non-scaling-stroke" points="${points(underwater(p), j=>240*j/(p.wealth.length-1), v=>1-29*v/scale)}"/>`;
    });
  }

  function inspect() {
    const i = +val("inspect"), {series,x,y} = chart;
    el("cursor").textContent = date(i);
    el("inspect").setAttribute("aria-valuetext", [date(i),...series.map(s=>s.name+" "+pct(s.values[i]))].join(", "));
    el("keys").innerHTML = series.map(({name,values,style}) =>
      `<span class="${style}">${name} &nbsp;${pct(values[i])}</span>`).join("");
    el("pin").setAttribute("transform", "translate("+x(i)+",0)");
    el("marks").innerHTML = series.map(({values,color}) =>
      `<circle cx="0" cy="${y(values[i])}" r="4" fill="${color}" stroke="var(--panel)"/>`).join("");
  }
  function plot() {
    const width = el("graph").clientWidth, height = width < 520 ? 192 : 242;
    const measure = val("metric")==="loss" ? underwater : net;
    const series = [val("method"),val("control")].map((m,i) => ({
      name:names[m], values:measure(path(m)), style:i?"reference":"selected", color:i?"var(--spy)":"var(--accent)"
    }));
    const values = series.flatMap(s=>s.values);
    const n = series[0].values.length-1;
    const left = 51, right = width-8;
    const lo = Math.floor(Math.min(0,...values)*100)/100;
    const hi = Math.ceil(Math.max(0,...values)*100)/100;
    const x = i => left+(right-left)*i/n, y = v => 8+(height-16)*(hi-v)/(hi-lo || 1);
    chart = {series,x,y,left,right,n};
    const grid = Array.from({length:5},(_,i) => {
      const v = lo+(hi-lo)*i/4;
      return `<line x1="${left}" x2="${right}" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)"/>
        <text x="0" y="${y(v)+4}">${pct(v,1)}</text>`;
    }).join("");
    let mark = 0;
    const bounds = current==="walk" ? path(val("method")).fills.slice(1) :
      scenarios[current].phases.slice(0,-1).map(p=>mark+=p.sessions);
    const axes = bounds.map(i=>`<path d="M${x(i)} 8V${height-8}" stroke="var(--border)" stroke-dasharray="3 4"/>`).join("");
    const lines = series.map(({values,color},i)=>`<polyline points="${points(values,x,y)}" fill="none"
      stroke="${color}" stroke-width="2.4" stroke-linejoin="round" stroke-dasharray="${i?"6 4":"none"}"/>`).join("");
    const caption = el("metric").selectedOptions[0].text+" from "+date(0)+" through "+date(n);
    el("graph").innerHTML = `<svg viewBox="0 0 ${width} ${height+27}" aria-label="${caption}" role="img">
      ${grid}${axes}<path d="M${left} ${y(0)}H${right}" stroke="var(--soft)"/>${lines}
      <g id="pin"><path d="M0 8V${height-8}" stroke="var(--soft)"/><g id="marks"></g></g>
      <text x="${left}" y="${height+15}">${date(0)}</text>
      <text x="${right}" text-anchor="end" y="${height+15}">${date(n)}</text></svg>`;
    inspect();
  }

  function friction(a, b) {
    const m = val("method"), free = path(m,current,"free"), prompt = path(m,current,"free",0);
    el("charges").innerHTML = row("Initial charges",usd(a.entry))+row("Later charges",usd(a.paid-a.entry))+
      row("Gross turnover incl. entry",pct(a.turnover))+
      row("Cost effect at final close",usd(end(a)-end(free)))+
      row("Delay effect before costs",usd(end(free)-end(prompt)));
    const c = data.costs[val("cost")];
    const benchmark = names[val("control")];
    el("fills").innerHTML = table("Trading costs by fill",
      ["Scheduled","Filled",names[m]+" traded","Charges",benchmark+" traded","Charges"],
      a.periods.map((p,i)=>[date(p.scheduled),date(p.filled),usd(p.traded),usd(p.fees),
        usd(b.periods[i].traded),usd(b.periods[i].fees)]));
    el("breakdown").innerHTML = `<p>Per dollar bought or sold, in basis points. Commission ${c.commission_bps},
      slippage ${c.slippage_bps}, half spread ${symbols.map(s=>s+" "+c.half_spread_bps[s]).join(", ")}.
      Invented rates, full fills, no taxes or closing sale.</p>`+
      row("Commission",usd(a.commission))+row("Half spreads",usd(a.spread))+row("Slippage",usd(a.slippage))+
      row("Benchmark charges",usd(b.paid))+
      "<p>The cost effect includes compounding at the selected delay. The delay effect compares fee-free paths with and without the extra wait. Both effects add to the difference from scheduled fills without additional delay at zero cost.</p>";
  }

  function allocation(methods) {
    const walk = current==="walk";
    const selected = walk && val("window") !== "";
    const index = selected ? +val("window") : -1;
    el("basis").textContent = !walk ? "Held at entry" : selected ? "Period "+(index+1)+" targets" : "Final scheduled refit";
    el("allocation").innerHTML = methods.map(method=>{
      const w = data.weights[method].at(index);
      return `<b>${names[method]}</b><div class="stack">${symbols.map((s,i)=>
        `<i style="width:${pct(w[s],6)};background:var(--${colors[i]})"></i>`).join("")}</div>
        <div class="row">${symbols.map((s,i)=>`<span><i class="dot" style="--c:var(--${colors[i]})"></i>${s} ${pct(w[s],1)}</span>`).join("")}</div>`;
    }).join("");
    el("fit").textContent = "Fit through "+data.folds.at(index).decision+
      " on 252 synthetic returns with a 60% cap and 50% covariance shrinkage. "+
      (walk?"All targets appear below.":"Each shock begins with the last walk-forward targets.");
  }

  function study(method, control, a, b) {
    if (current!=="walk") {
      el("study-title").textContent = "Crisis assumptions";
      el("study-note").textContent = "Each row shows cumulative asset returns during one phase. "+
        (val("speed") ? "Half of each phase’s log return arrives on its first day. The rest accrues evenly." :
          "Daily returns are constant within each phase.")+
        " Phase endpoints stay fixed across both timings. Vertical guides separate phases. No probabilities are assigned.";
      el("study-table").innerHTML = table("Phase returns", ["Phase","Sessions",...symbols],
        scenarios[current].phases.map(p=>[p.name,p.sessions,...symbols.map(s=>pct(p.targets[s]))]));
      return;
    }
    el("study-title").textContent = "Walk-forward windows";
    el("study-note").textContent = "Vertical guides mark actual fills. Each row includes its own trade costs and earns through the next fill close, before the next trade. The last row ends at the final close. Weights show the selected portfolio at each fill.";
    el("study-table").innerHTML = table("Fill-to-fill returns", ["Train from","Decision","Scheduled","Filled","Through","Returns",...symbols,names[method],names[control]],
      data.folds.map((f,i)=>{
        const p = a.periods[i];
        return [f.first_session,f.decision,f.entry,date(p.filled),date(p.through),p.through-p.filled,
          ...symbols.map(s=>pct(data.weights[method][i][s],1)),pct(p.gain),pct(b.periods[i].gain)];
      }));
  }

  function stability() {
    const method = val("method");
    el("stability-title").textContent = names[method]+" stability";
    const sample = data.stability[method].filter(s=>s.lookback===+val("lookback"));
    el("sensitivity-note").textContent = "Compare each target with the 252-return, 60% cap, 50% shrinkage fit on the same eight dates. Distance is the share of capital that would move. Mean change compares consecutive targets before market drift. Cap hits count dates when any weight reached the limit. Changing the lookback affects this table only.";
    const setup = s => [pct(s.cap,0),pct(s.shrinkage,0)];
    el("grid").innerHTML = table(names[method]+" sensitivity", ["Cap","Shrinkage","Mean distance","Max distance","Mean change","Cap hits"],
      sample.map(s=>[...setup(s),pct(s.mean_distance),pct(s.max_distance),pct(s.mean_turnover),
        s.weights.filter(w=>symbols.some(k=>+w[k]===+s.cap)).length+" / "+s.weights.length]));
    el("grid").querySelectorAll("tbody tr").forEach((tr,i)=>{
      const s = sample[i];
      tr.classList.toggle("current",s.lookback===252 && +s.cap===.6 && +s.shrinkage===.5);
      tr.cells[2].classList.add("bar-cell");
      tr.cells[2].style.setProperty("--size",pct(s.mean_distance));
    });
    el("ranges-table").innerHTML = table(names[method]+" ranges", ["Cap","Shrinkage",...symbols],
      sample.map(s=>[...setup(s),...symbols.map(k=>pct(s.low[k],1)+" – "+pct(s.high[k],1))]));
  }

  function attribution() {
    const method = val("method"), control = val("control"), index = val("window");
    const sample = m => {
      const full = path(m).attribution;
      return index === "" ? full : full.periods[+index];
    };
    const a = sample(method), b = sample(control);
    allocation([method,control]);
    const period = index !== "";
    const measure = period ? "period_contribution" : "contribution";
    const gap = s => a.assets[s][measure] - b.assets[s][measure];
    const limit = Math.max(...symbols.map(s=>Math.abs(gap(s)))) || 1;
    const scope = index === "" ? "Full path" : date(a.start)+" to "+date(a.through);
    el("attribution-note").textContent = scope+" · "+names[method]+" minus "+names[control]+
      " · "+pp(a.total[measure]-b.total[measure])+" net return gap.";
    el("period-note").hidden = !period;
    if (period) {
      el("period-note").textContent = "Net dollar gap "+usd(a.total.net-b.total.net)+
        " · "+pp(a.total.contribution-b.total.contribution)+" of original cash. Only this figure adds across periods.";
    }
    for (const id of ["study-table","fills"]) {
      el(id).querySelectorAll("tbody tr").forEach((tr,i)=>tr.classList.toggle("current",period && i===+index));
    }
    el("drivers").innerHTML = symbols.map(s=>{
      const x = gap(s), w = 50*Math.abs(x)/limit;
      return `<div><b>${s}</b><div class="track"><i style="width:${w}%;left:${x<0?50-w:50}%;background:var(--${x<0?"amber":"accent"})"></i></div><span>${pp(x)}</span></div>`;
    }).join("");
    const rows = [...symbols.map(s=>[s,a.assets[s],b.assets[s]]),["Total",a.total,b.total]];
    el("contributions").innerHTML = table("Gain attribution in USD",
      ["ETF","Gross gain","Fees","Net gain","Benchmark gross","Benchmark fees","Benchmark net","Net gap"],
      rows.map(([s,u,v])=>[s,usd(u.gross),usd(u.fees),usd(u.net),usd(v.gross),usd(v.fees),usd(v.net),usd(u.net-v.net)]));
    el("windows").querySelectorAll("button").forEach((btn,i)=>btn.setAttribute("aria-pressed",String(index===String(i))));
  }

  function evidence(method, control) {
    const walk = current==="walk", select = el("window");
    el("confidence").hidden = el("window-label").hidden = !walk;
    select.replaceChildren(new Option("Full path",""));
    if (walk) {
      const stats = data.confidence[[control,val("cost"),val("delay")].join("/")];
      const trial = stats.trials[method], n = trial.periods.length;
      const bp = x => (x*1e4).toFixed(2);
      const range = pair => pair ? pair.map(bp).join(" to ") : "Unavailable";
      el("persistence").textContent = names[method]+" beat "+names[control]+" in "+trial.wins+" of "+n+
        " periods ("+trial.ties+" tied). Select a period to see its ETF contributions above.";
      el("windows").replaceChildren(...trial.periods.map((p,i)=>{
        const label = date(p.filled)+" to "+date(p.through);
        select.add(new Option(label,String(i)));
        const button = document.createElement("button");
        button.innerHTML = `<span>Period ${i+1}</span><b>${pp(p.excess)}</b>`;
        button.setAttribute("aria-label",label+", net return difference "+pp(p.excess));
        button.onclick = () => {
          select.value = select.value===String(i) ? "" : String(i);
          attribution();
          el("attribution").scrollIntoView({block:"nearest"});
        };
        return button;
      }));
      const methods = [method,method==="parity"?"minimum":"parity"];
      el("estimates").innerHTML = table("Paired daily excess in basis points",
        ["Portfolio","Mean gap (bp/day)","Joint 95% interval","Omit one period","Holm p-value"],
        methods.map(key=>{
          const t = stats.trials[key];
          return [names[key],bp(t.mean_daily_excess),range(t.simultaneous_ci),range(t.leave_one_out_range),
            t.p_holm===null ? "Unavailable" : t.p_holm.toFixed(4)];
        }));
      el("inference").textContent = "The buttons show compounded return gaps. The table uses "+stats.block+
        "-session blocks. Omit one period shows how the daily mean changes when each period is removed in turn.";
      const samples = Object.entries({...trial.sensitivity,[stats.block]:trial});
      const direction = ci => !ci ? "Unavailable" : ci[0]>0 ? "Above zero" : ci[1]<0 ? "Below zero" : "Includes zero";
      el("dependence").innerHTML = table("Block sensitivity in basis points",
        [names[method]+" · block length","Joint 95% interval (bp/day)","Position","Holm p-value"],
        samples.map(([n,t])=>[n+" sessions"+(+n===stats.block?" · primary":""),
          range(t.simultaneous_ci),direction(t.simultaneous_ci),t.p_holm===null?"Unavailable":t.p_holm.toFixed(4)]));
      el("block-note").textContent = "Longer blocks keep more neighboring days together. "+
        "The 5- and 42-session checks use the same trades. Each interval covers both methods at one block length only.";
      el("assumptions").textContent = stats.sessions+" paired daily returns, resampled together in "+
        stats.block+"-session circular blocks for the primary comparison across "+stats.draws.toLocaleString("en-US")+
        " draws. Each trading charge enters the first return after its fill. The one-sided Holm test asks whether the mean gap exceeds zero. Joint intervals are two-sided.";
    }
    attribution();
  }

  function compare(method, control) {
    const walk = current==="walk", benchmark = path(control);
    const stats = walk && data.confidence[[control,val("cost"),val("delay")].join("/")].trials;
    const label = id => el(id).selectedOptions[0].text;
    const setup = walk ? "Walk-forward · every 63 sessions" :
      [scenarios[current].title,label("speed"),label("step")].join(" · ");
    const hold = !walk && val("step")==="0";
    el("match-note").textContent = setup+" · "+label("cost")+" costs · "+
      (hold?"no later trades":val("delay")==="0"?"scheduled fills":"two-session delay")+". Full path against "+names[control]+
      ". Select a name to change the portfolio or benchmark.";
    const methods = Object.keys(names);
    const headers = ["Portfolio","Net return","Gap","Max drawdown","Loss cushion","Trading costs","SPY gap","IEF gap","BIL gap"];
    if (walk) headers.push("95% interval (bp/day)");
    el("scorecard").innerHTML = table("Four portfolios under matched assumptions",headers,methods.map(m=>{
      const p = path(m), isBase = m===control;
      const row = ['<button data-method="'+m+'" aria-pressed="'+(m===method||isBase)+'">'+names[m]+"</button>",
        pct(total(p)),isBase?"—":pp(total(p)-total(benchmark)),pct(p.loss),
        isBase?"—":pp(p.loss-benchmark.loss),usd(p.paid),
        ...symbols.map(s=>isBase?"—":pp(p.attribution.assets[s].contribution-benchmark.attribution.assets[s].contribution))];
      if (walk) {
        const ci = stats[m]?.simultaneous_ci;
        row.push(ci ? ci.map(v=>(v*1e4).toFixed(2)).join(" to ") : stats[m]?"Unavailable":"—");
      }
      return row;
    }));
    el("scorecard").querySelectorAll("button").forEach(button=>{
      const m = button.dataset.method;
      button.closest("tr").className = m===method?"active":m===control?"benchmark":"";
      const role = m==="equal" || m==="passive" ? "control" : "method";
      button.setAttribute("aria-label",names[m]+" as "+(role==="control"?"benchmark":"portfolio"));
      button.onclick = () => {
        el(role).value = m;
        render();
        el("scorecard").querySelector('[data-method="'+m+'"]').focus({preventScroll:true});
      };
    });
    el("match-key").textContent = "Positive cushion means a smaller worst loss. ETF gaps include trading costs and sum to the net return gap before rounding. "+
      (walk?"Joint intervals cover mean daily gaps for the two fitted portfolios, conditional on their observed trades.":
        "Each shock follows a fixed sequence, so no sampling interval is shown.");

    const options = [...el("cost").options];
    const alternatives = (hold?["0"]:["0","2"]).flatMap(delay=>options.map(({value:cost,text})=>{
      const a = path(method,current,cost,delay), b = path(control,current,cost,delay);
      return {cost,delay,text,gap:total(a)-total(b),cushion:a.loss-b.loss};
    }));
    const gaps = alternatives.map(x=>x.gap);
    const limit = Math.max(...gaps.map(Math.abs)) || 1;
    el("execution-note").textContent = names[method]+" minus "+names[control]+
      ". Select a net return gap to apply those assumptions across the page. "+
      (hold?"Buy and hold has no later orders to delay.":"Delayed fills move later trades by two sessions.");
    el("execution-grid").replaceChildren(...alternatives.map(({cost,delay,text,gap,cushion})=>{
      const button = document.createElement("button");
      button.dataset.setting = cost+delay;
      button.setAttribute("aria-pressed",String(cost===val("cost") && (hold || delay===val("delay"))));
      const w = 50*Math.abs(gap)/limit;
      button.innerHTML = "<span>"+text+(hold?"":delay==="0"?" · scheduled":" · delayed")+"</span><b>"+pp(gap)+
        '</b><i aria-hidden="true" style="--size:'+w+'%;--left:'+(gap<0?50-w:50)+'%;--bar:var(--'+
        (gap<0?"amber":"accent")+')"></i><span>Cushion '+pp(cushion)+"</span>";
      button.onclick = () => {
        el("cost").value = cost;
        if (!hold) el("delay").value = delay;
        render();
        el("execution-grid").querySelector('[data-setting="'+cost+delay+'"]').focus({preventScroll:true});
      };
      return button;
    }));
    el("execution-range").textContent = "Net return gap ranges from "+pp(Math.min(...gaps))+" to "+
      pp(Math.max(...gaps))+" across "+gaps.length+" settings. Bars share a scale centered at zero.";
  }

  function refitPanel(method, control) {
    el("refits").hidden = current!=="walk";
    if (current!=="walk") return;
    const report = data.refits[val("cost")+"/"+val("delay")];
    const trial = report.trials[method], pair = trial.benchmarks[control];
    el("refit-scope").textContent = names[method]+" vs "+names[control]+" · "+
      el("cost").selectedOptions[0].text+" costs · "+(report.delay?"two-session delay":"scheduled fills")+
      ". Each of "+report.draws+" synthetic histories uses "+report.block+"-session blocks. "+
      "Refit recalculates all eight targets. Frozen replays the original targets on the same history.";
    el("refit-bands").innerHTML = [["net_return_gap","Net return gap"],["drawdown_cushion","Loss cushion"]]
      .map(([key,title])=>{
        const rows = [["Refit",pair.refit[key]],["Frozen",pair.frozen[key]]];
        const limit = Math.max(...rows.flatMap(([,q])=>[Math.abs(q.p05),Math.abs(q.p95)])) || 1;
        const pos = x=>50+47*x/limit;
        return "<div><h3>"+title+"</h3>"+rows.map(([label,q],i)=>
          '<div class="row"><b class="'+(i?"reference":"selected")+'">'+label+' · '+pp(q.median)+
          '</b><span>'+pp(q.p05)+' to '+pp(q.p95)+'</span></div><div aria-hidden="true" class="rail '+
          (i?"reference":"selected")+'"><i style="left:'+pos(q.p05)+'%;width:'+(pos(q.p95)-pos(q.p05))+
          '%"></i><b style="left:'+pos(q.median)+'%"></b></div>').join("")+"</div>";
      }).join("");
    const count = (n,label)=>"<span><b>"+n+"/"+report.draws+"</b> "+label+"</span>";
    el("refit-counts").innerHTML = "<strong>Refit vs benchmark</strong>"+
      count(pair.refit.positive_net_gaps,"higher return")+count(pair.refit.smaller_losses,"smaller loss")+
      count(pair.refit.higher_return_and_smaller_loss,"both");
    const delta = trial.refit_minus_frozen;
    const paired = q=>pp(q.median)+" ("+pp(q.p05)+" to "+pp(q.p95)+")";
    el("refit-difference").textContent = "Refit minus frozen, calculated within each history. "+
      "Median net return change "+paired(delta.net_return_gap)+" · median change in cushion "+
      paired(delta.drawdown_cushion)+". Each metric has its own scale.";
  }

  function render() {
    const method = val("method"), control = val("control"), a = path(method), b = path(control);
    const scenario = scenarios[current];
    el("schedule").hidden = current==="walk";
    el("timing").hidden = current==="walk";
    choices();
    stability();
    el("scenario-title").textContent = scenario.title;
    el("description").textContent = scenario.description+(current==="walk" ? "" :
      (val("speed") ? " Each phase starts with half its log return on day one." : " Each phase progresses evenly.")+
      (val("step")==="0" ? " Buy and hold has no later trades to delay." : ""));
    const metric = (label, value, hint) => `<div><span>${label}</span><strong>${value}</strong><small>${hint}</small></div>`;
    el("metrics").innerHTML =
      metric("Max drawdown",pct(a.loss),pp(a.loss-b.loss)+" vs benchmark")+
      metric("Net return",pct(total(a)),pp(total(a)-total(b))+" vs benchmark")+
      metric("Recovery time",recovery(a),a.trough===null?"No drawdown":a.recovery===null?
        (a.wealth.length-1-a.trough)+" sessions since low":"From trough to prior high")+
      metric("Trading costs",usd(a.paid),a.fills.length+(a.fills.length===1 ? " fill" : " fills"));
    el("inspect").max = a.wealth.length-1;
    el("inspect").value = a.trough ?? a.wealth.length-1;
    plot();
    el("episodes").innerHTML = table("Portfolio comparison",
      ["Portfolio","Ending wealth","Return","Max drawdown","Peak","Trough","Recovery","Underwater","Final drawdown","Costs"],
      [a,b].map((p,i)=>{
        const elapsed = (p.recovery ?? p.wealth.length-1) - (p.peak ?? 0);
        return [names[i?control:method],usd(end(p)),pct(total(p)),pct(p.loss),
          p.trough===null?"—":p.peak===null?"Starting cash":date(p.peak), p.trough===null?"—":date(p.trough),
          p.recovery===null?recovery(p):date(p.recovery),p.trough===null?"—":elapsed+" sessions"+(p.recovery===null?" · open":""),
          pct(underwater(p).at(-1)),usd(p.paid)];
      }));
    compare(method,control);
    refitPanel(method,control);
    friction(a,b);
    study(method,control,a,b);
    evidence(method,control);
  }

  el("theme").onclick = () => document.documentElement.classList.toggle("dark");
  el("settings").onchange = render;
  el("window").onchange = attribution;
  el("metric").onchange = plot;
  el("lookback").onchange = stability;
  el("inspect").oninput = inspect;
  function point(e) {
    const {left,right,n} = chart;
    el("inspect").value = Math.round(n*(e.clientX-el("graph").getBoundingClientRect().left-left)/(right-left));
    inspect();
  }
  el("graph").onpointerdown = point;
  el("graph").onpointermove = e => { if (e.pointerType==="mouse") point(e); };
  const {checks} = data;
  el("checks").textContent = checks.paths+" paths verified across "+checks.marks.toLocaleString("en-US")+" closes.";
  el("audit").textContent = "A separate calculation tracks units and prices and iterates on charges from "+usd(+data.cash)+
    " starting cash. It checks holdings, trade amounts, fee components, turnover, drawdown and fill-to-fill returns. Largest wealth difference in USD was "+
    checks.max_wealth_error_usd.toExponential(3)+". These checks cover arithmetic only. Synthetic snapshot SHA-256 "+data.snapshot;
  render();
  new ResizeObserver(plot).observe(el("graph"));
})();
