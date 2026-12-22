/* Private archive result viewer. Derive every panel from a single replayed receipt. */
(() => {
  "use strict";
  const initial = 10000;
  const dollars = new Intl.NumberFormat("en-US", {style:"currency", currency:"USD"});
  const signed = new Intl.NumberFormat("en-US", {style:"currency", currency:"USD", signDisplay:"exceptZero"});
  const percent = new Intl.NumberFormat("en-US", {style:"percent", minimumFractionDigits:2});
  const axisMoney = new Intl.NumberFormat("en-US", {style:"currency", currency:"USD",
    notation:"compact", maximumFractionDigits:2});
  const colors = ["var(--a)", "var(--b)", "var(--dim)", "var(--focus)"];
  const patterns = ["none","9 5","2 3","10 4 2 4"];
  const charts = new WeakMap();

  function add(parent, tag, text) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    parent.append(node);
    return node;
  }

  function svg(parent, tag, attrs) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    parent.append(node);
    return node;
  }

  function table(parent, label, headings) {
    const box = add(parent, "div");
    box.style.overflow = "auto";
    box.tabIndex = 0;
    box.setAttribute("role", "region");
    box.setAttribute("aria-label", label);
    const grid = add(box, "table");
    grid.setAttribute("aria-label", label);
    const row = add(add(grid, "thead"), "tr");
    for (const heading of headings) add(row, "th", heading).scope = "col";
    return add(grid, "tbody");
  }

  function select(parent, name, options) {
    const node = add(add(parent, "label", name), "select");
    for (const [value, label] of options) node.add(new Option(label, value));
    return node;
  }

  function performance(data, root, series) {
    const days = data.days;
    const tools = add(root, "div");
    tools.className = "tools";
    const modes = ["Wealth", "Drawdown"].map((title, i) => {
      const button = add(tools, "button", title);
      button.type = "button";
      button.onclick = () => { loss = !!i; draw(); };
      return button;
    });
    const date = add(tools, "strong");
    const legend = add(root, "div");
    legend.className = "fields";
    const values = series.map(({label}, i) => {
      const card = add(legend, "div");
      card.style.cssText = "padding:8px 12px;border-radius:8px;background:var(--wash);overflow-wrap:anywhere";
      const sample = svg(card,"svg",{viewBox:"0 0 36 10","aria-hidden":true});
      sample.style.cssText="display:inline-block;width:36px;height:10px;margin-right:6px";
      svg(sample,"line",{x1:0,y1:5,x2:36,y2:5,stroke:colors[i],"stroke-width":3,
        "stroke-dasharray":patterns[i]});
      const name = add(card, "span", label);
      name.style.cssText = "font-weight:600;font-size:13px";
      const value = add(card, "strong");
      value.style.cssText = "display:block;font-size:18px";
      return value;
    });
    const graph = svg(root, "svg", {role:"img"});
    graph.style.cssText = "width:100%;max-width:none;display:block;cursor:crosshair;touch-action:pan-y";
    const slider = add(add(root, "label", "Inspect a trading close"), "input");
    slider.type = "range";
    slider.min = 0;
    slider.max = days.length-1;
    slider.value = slider.max;
    slider.style.accentColor = "var(--a)";
    const note = add(root, "p");
    let loss = false;
    function draw() {
      for (const [i,button] of modes.entries()) {
        button.setAttribute("aria-pressed", String(!!i === loss));
        button.classList.toggle("primary", !!i === loss);
      }
      note.textContent = loss ? "Drawdown measures the decline from each account’s running peak, including the initial $10,000."
        : "Account values in USD after fees. Drag the slider or use the arrow keys to inspect a close.";
      const width = Math.max(220, Math.round(graph.getBoundingClientRect().width));
      const left = 70, right = width-8, top = 23, bottom = width<500 ? 178 : 235;
      const end = days.length-1;
      const paths = series.map(s => loss ? s.drawdowns : s.wealth);
      const low = Math.min(loss ? 0 : initial, ...paths.map(p=>Math.min(...p)));
      const high = Math.max(loss ? 0 : initial, ...paths.map(p=>Math.max(...p)));
      const range = high-low || (loss ? .01 : 1);
      const x = i => left+(right-left)*i/(end||1);
      const y = n => top+(bottom-top)*(high-n)/range;
      graph.replaceChildren();
      graph.setAttribute("viewBox", "0 0 "+width+" "+(bottom+30));
      graph.setAttribute("aria-label", (loss ? "Drawdown" : "Net wealth")+" by trading session, "+days[0]+" to "+days[end]);
      function text(x, y, anchor, label) {
        svg(graph,"text",{x,y,"text-anchor":anchor,fill:"var(--dim)","font-size":11}).textContent=label;
      }
      for(let j=0;j<=4;j++){
        const n = high-range*j/4;
        svg(graph,"line",{x1:left,x2:right,y1:y(n),y2:y(n),stroke:"var(--line)"});
        text(left-8,y(n)+4,"end",loss ? percent.format(n) : axisMoney.format(n));
      }
      text(left,bottom+21,"start",days[0]);
      text(right,bottom+21,"end",days[end]);
      if(width>450) text(x(Math.floor(end/2)),bottom+21,"middle",days[Math.floor(end/2)]);
      for (let i=paths.length-1;i>=0;i--) {
        const points = paths[i].map((value,j)=>x(j).toFixed(2)+","+y(value).toFixed(2)).join(" ");
        svg(graph,"polyline",{points,stroke:colors[i],fill:"none","stroke-width":i?1.7:2.5,
          "stroke-dasharray":patterns[i]});
      }
      const line = svg(graph,"line",{y1:top,y2:bottom,stroke:"currentColor",opacity:0.55});
      const marks = paths.map((_,i)=>svg(graph,"circle",{r:4,fill:colors[i],stroke:"var(--paper)"}));
      function inspect() {
        const j = Number(slider.value);
        date.textContent = days[j];
        line.setAttribute("x1",x(j));
        line.setAttribute("x2",x(j));
        for (const [i,path] of paths.entries()) {
          marks[i].setAttribute("cx",x(j));
          marks[i].setAttribute("cy",y(path[j]));
          values[i].textContent = (loss ? percent : dollars).format(path[j]);
        }
        slider.setAttribute("aria-valuetext",days[j]+" · "+series.map((s,i)=>s.label+" "+values[i].textContent).join(", "));
      }
      graph.onpointerdown = graph.onpointermove = e => {
        const box = graph.getBoundingClientRect();
        slider.value = Math.round(end*((e.clientX-box.left)*width/box.width-left)/(right-left));
        inspect();
      };
      slider.oninput = inspect;
      inspect();
    }
    draw();
    let lastWidth;
    const observer = new ResizeObserver(([entry]) => {
      const width = Math.round(entry.contentRect.width);
      if (width && width !== lastWidth) {
        lastWidth = width;
        draw();
      }
    });
    observer.observe(root);
    charts.set(root,observer);
  }

  function annual(days, root, series) {
    add(root,"h3","Calendar returns");
    add(root,"p","First year measured from the initial $10,000. Later years use the previous year’s final close.");
    const rows = table(root,"Annual net returns",["Year",...series.map(s=>s.label)]);
    let previous = -1;
    for (const [i,day] of days.entries()) {
      const year = day.slice(0,4);
      if (days[i+1]?.startsWith(year)) continue;
      const row = add(rows,"tr");
      add(row,"th",year).scope="row";
      for (const {wealth} of series) {
        const rate = wealth[i]/(previous<0 ? initial : wealth[previous])-1;
        const cell = add(row,"td",percent.format(rate));
        if (rate < 0) cell.style.color = "var(--b)";
      }
      previous = i;
    }
  }

  function ledger(data, root) {
    const events = data.rebalances;
    if (!events?.length) return;
    add(root,"h3","Strategy holdings and trades");
    if (data.detail_stride>1) add(root,"p","Sampled ledger · "+events.length+" of "+data.fills+" rebalances shown. Each listed date includes all positions and trades.");
    const controls = add(root,"div");
    controls.className = "fields";
    const date = select(controls,"Execution close",events.map((v,i)=>[i,v.fill]));
    date.selectedIndex = events.length-1;
    const order = select(controls,"Sort by",[
      ["weight","Largest weight"],["risk","Highest risk share"],["trade","Largest absolute trade"],["symbol","Ticker"]
    ]);
    const search = add(add(controls,"label","Find a ticker"),"input");
    search.type="search";
    const summary = add(root,"p");
    summary.setAttribute("role","status");
    const rows = table(root,"Rebalance details",["ETF","Weight","Trade (USD)","Risk share"]);
    const nav = add(root,"div");
    nav.className = "tools";
    const prev = add(nav,"button","Previous holdings");
    const next = add(nav,"button","Next holdings");
    prev.type=next.type="button";
    const count = add(nav,"span");
    count.setAttribute("role","status");
    const note = add(root,"p","Positive trades buy shares and negative trades sell them. Risk share measures each fund’s contribution to estimated portfolio variance. The estimate uses the strategy lookback and 20% diagonal covariance shrinkage. A negative share offsets risk. A dash means unavailable.");
    note.style.fontSize="13px";
    let page=0, matches=[];
    const size=25;
    function render(){
      const from=page*size;
      rows.replaceChildren();
      for(const p of matches.slice(from,from+size)){
        const row=add(rows,"tr");
        add(row,"th",p.symbol).scope="row";
        add(row,"td",percent.format(p.weight));
        const trade=add(row,"td",signed.format(p.trade));
        if(p.trade) trade.style.color=p.trade<0 ? "var(--b)" : "var(--a)";
        add(row,"td",p.risk==null?"—":percent.format(p.risk));
      }
      prev.disabled=page===0;
      next.disabled=from+size>=matches.length;
      prev.hidden=next.hidden=matches.length<=size;
      count.textContent=matches.length ? (from+1)+"–"+Math.min(from+size,matches.length)+" of "+matches.length :
        (search.value.trim() ? "No matching tickers." : "No holdings or trades at this close.");
    }
    function refresh(){
      const current=events[date.selectedIndex];
      summary.textContent="Decision "+current.decision+" · Cash "+percent.format(current.cash)+
        " · Fee "+dollars.format(current.fee)+" · Turnover "+percent.format(current.turnover);
      const c=current.counts;
      if(c)summary.textContent+=" · "+c.liquid+" liquid · "+c.passing+" passed filters · "+
        c.selected+" selected · "+c.invested+" invested";
      const term=search.value.trim().toUpperCase();
      matches=current.positions.filter(p=>p.symbol.toUpperCase().includes(term));
      const score=p=>order.value==="trade"?Math.abs(p.trade):p[order.value]??-Infinity;
      matches.sort((a,b)=>(order.value==="symbol"?0:score(b)-score(a))||a.symbol.localeCompare(b.symbol));
      page=0;
      render();
    }
    prev.onclick=()=>{page--;render();};
    next.onclick=()=>{page++;render();};
    date.onchange=order.onchange=search.oninput=refresh;
    refresh();
  }

  window.archiveDashboard = (data,root) => {
    charts.get(root)?.disconnect();
    root.replaceChildren();
    const labels = {strategy:"Strategy",reset:"Reset",hold:"Hold",benchmark:data.plan?.settings?.benchmark||"Benchmark"};
    const series = Object.keys(labels).filter(key=>data.wealth[key]).map(key=>{
      const wealth=data.wealth[key];
      let peak=initial;
      const drawdowns=wealth.map(value=>{
        peak=Math.max(peak,value);
        return value/peak-1;
      });
      return {label:labels[key],wealth,drawdowns};
    });
    const strategy=series[0];
    const low=strategy.drawdowns.reduce((a,x,i)=>x<strategy.drawdowns[a]?i:a,0);
    if(strategy.drawdowns[low]<0){
      let high=-1,peak=initial;
      for(let i=0;i<=low;i++){
        if(strategy.wealth[i]>=peak){high=i;peak=strategy.wealth[i];}
      }
      const recovery=strategy.wealth.findIndex((v,i)=>i>low&&v>=peak);
      add(root,"p","Deepest strategy drawdown · "+percent.format(-strategy.drawdowns[low])+
        " from "+(high<0?"initial capital":data.days[high])+" to "+data.days[low]+
        (recovery<0?" · Unrecovered at period end":" · Recovered "+data.days[recovery]));
    }
    performance(data,root,series);
    annual(data.days,root,series);
    ledger(data,root);
  };
})();
