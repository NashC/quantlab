"use strict";
globalThis.mountSignalWeights=function(root,calculate,metadata,context){
 const names=["SPY","AGG","BIL","GLD","EFA"];
 root.innerHTML=`<h3>Continuous portfolios</h3>
 <p>One account per portfolio across complete test years. Positions drift until the next fill. Each annual model starts its selection with no incumbents. Passive weights reset on the same schedule. Each tilt replaces part of the 60/40 allocation.</p>
 <div class="grid"></div><p role="status"></p>
 <button type="button">Compare portfolios</button> <button type="button" disabled>Download continuous report</button>
 <div class="output"></div>`;
 const grid=root.querySelector(".grid"),out=root.querySelector(".output"),note=root.querySelector("[role=status]");
 const [compare,save]=root.querySelectorAll("button");
 let result,exploration,decision;
 const fields=names.map((name,i)=>{
  const label=document.createElement("label"),input=document.createElement("input");
  label.textContent=name+" (%)";input.type="number";input.min=0;input.max=100;input.step="any";input.value=[40,30,0,10,20][i];
  label.append(input);grid.append(label);input.oninput=reset;return input;
 });
 const presets=document.createElement("select");
 presets.setAttribute("aria-label","Start from portfolio");
 presets.add(new Option("Choose starting weights",""));
 const choices=signalMixes([40,30,0,10,20]);
 choices.forEach(([name],i)=>presets.add(new Option(name==="Custom"?"Reset custom weights":name,String(i))));
 grid.before(presets);
 presets.onchange=()=>{
  if(!presets.value)return;
  const weights=choices[+presets.value][1];
  fields.forEach((input,i)=>input.value=+(100*(weights[names[i]]||0)).toFixed(8));
  presets.value="";reset();
 };
 function reset(){
  exploration=null;result=null;save.disabled=true;out.replaceChildren();
  const total=fields.reduce((sum,x)=>sum+x.valueAsNumber,0);
  note.textContent=Number.isFinite(total)?"Total "+total.toFixed(2)+"% · Compare to apply weights.":"Complete all five weights.";
 }
 function table(headers){
  const wrap=document.createElement("div"),t=document.createElement("table"),h=t.createTHead().insertRow(),body=t.createTBody();
  wrap.className="scroll";wrap.append(t);out.append(wrap);
  for(const name of headers){const th=document.createElement("th");th.textContent=name;h.append(th);}
  return values=>{const r=body.insertRow();for(const v of values)r.insertCell().textContent=v;};
 }
 const pct=x=>Number.isFinite(x)?(100*x).toFixed(2)+"%":"—";
 function run(){
  reset();
  try{
   result=calculate(fields.map(x=>x.valueAsNumber));
   const {start,end,rows,mixes}=result;
   note.textContent=start+" – "+end+" · "+metadata.frequency+" · "+metadata.bp+" bp per side · "+metadata.valuation+" · total 100%";
   const line=table(["Portfolio","Target weights","End per $10k","Net CAGR","Drawdown","Volatility","Fees per $10k","Recovery sessions"]);
   for(const {name,net,reason} of rows){
    const weights=mixes.find(([k])=>k===name)?.[1];
    const label=weights?Object.entries(weights).map(([k,x])=>k+" "+pct(x)).join(", "):name==="SPY"?"Buy and hold":"Annual model";
    line([name,label,reason||"$"+(net.nav*10000).toFixed(2),pct(net?.cagr),pct(-net?.drawdown),pct(net?.volatility),
     net?"$"+(net.fees*10000).toFixed(2):"—",net?net.recovery??"Open":"—"]);
   }
   const caption=document.createElement("p");caption.textContent="Overlapping month-end windows use net wealth. The first month-end is the initial anchor. Wins compare annualized returns with SPY.";out.append(caption);
   const rolling=table(["Portfolio","Years","Windows","Wins vs SPY","Worst CAGR","Worst period","Best CAGR","Best period"]);
   for(const row of rows)for(const [i,x] of (row.rolling||[]).entries())
    rolling([row.name,i?5:3,x.rows.length,x.rows.length&&row.name!=="SPY"?x.wins:"—",pct(x.worst),x.low?x.low.start+" – "+x.low.end:"—",pct(x.best),x.high?x.high.start+" – "+x.high.end:"—"]);
   if(!rows[0].net)caption.textContent="Rolling comparisons unavailable because SPY is blocked.";
   const ctx={...context,bp:metadata.bp,frequency:metadata.frequency,from:context.panel.days.indexOf(start),to:context.panel.days.indexOf(end)};
   decision=mountSignalDecision(out,ctx,rows);
   exploration=signalExplorer(out,ctx,mixes.at(-1)[1],weights=>{
    fields.forEach((x,i)=>x.value=Math.round(100*(weights[names[i]]||0)));run();
   });
   save.disabled=false;
  }catch(e){note.textContent=e.message;}
 }
 compare.onclick=run;
 save.onclick=()=>{
  if(!result)return;
  const {start,end,mixes,rows}=result;
  const file={format:"quantlab-continuous-v1",...metadata,start,end,mixes,exploration:exploration(),optimization:decision(),rows:rows.map(({path,...summary})=>summary)};
  const link=document.createElement("a");
  link.href=URL.createObjectURL(new Blob([JSON.stringify(file,null,2)],{type:"application/json"}));
  link.download="QuantLab-continuous-"+start+".json";link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
 };
 run();
};
