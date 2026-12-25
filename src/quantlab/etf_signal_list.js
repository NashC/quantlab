"use strict";
globalThis.mountSignalList=function(root,open,chart){
 root.innerHTML=`<h3>Compared in this tab</h3><p>Match universe, dates, rebalance schedule, cost and valuation. The strategy rule and its parameters can differ. Blocked results have no return.</p>
 <div class="scroll"><table><thead><tr><th>Rule and settings</th><th>Net CAGR</th><th>Drawdown</th><th>Volatility</th><th>Turnover</th><th>vs SPY</th><th>vs equal</th><th>Actions</th></tr></thead><tbody id="sigCompareRows"></tbody></table></div>
 <p id="sigMatch"></p><button type="button" id="sigForget">Clear comparison</button>`;
 const rows=root.querySelector("tbody"),note=root.querySelector("p[id]");
 const conditions=r=>({universe:signalScope(r),start:r.settings.start,end:r.settings.end,schedule:r.settings.frequency,cost:r.bp,valuation:r.valuation});
 const title=s=>s.rule+" · "+s.lookback+" sessions"+(s.rule==="momentum"?" · skip "+s.skip:"")+" · top "+s.count+" · buffer "+s.buffer;
 let list=[];
 function render(){
  root.hidden=!list.length;rows.replaceChildren();note.textContent="";
  if(!list.length){chart(null);return;}
  const first=list[0],s=first.settings;
  note.textContent=[signalScope(first),s.start+" – "+s.end,s.frequency,first.bp+" bp",first.valuation].join(" · ");
  const pct=v=>(100*v).toFixed(2)+"%";
  for(const r of list){
   const [a,e,b]=r.results,tr=rows.insertRow();
   const diff=x=>a.reason?"—":x.reason?"Unavailable":((a.cagr-x.cagr)*100).toFixed(2)+" pp";
   const values=a.reason?[a.reason,"—","—","—"]:[pct(a.cagr),pct(-a.drawdown),pct(a.volatility),pct(a.turnover)];
   for(const value of [title(r.settings),...values,diff(b),diff(e)])tr.insertCell().textContent=value;
   const cell=tr.insertCell();
   for(const [label,fn] of [["Open",()=>open(r)],["Remove",()=>{list=list.filter(x=>x!==r);render();}]]){
    const btn=document.createElement("button");btn.type="button";btn.textContent=label;btn.onclick=fn;cell.append(btn);
   }
  }
  chart(first.days,list.map(r=>[title(r.settings),r.results[0]]));
 }
 function clear(){list=[];render();}
 root.querySelector("button").onclick=clear;
 clear();
 return {clear,add(r){
  if(list.length){
   const base=conditions(list[0]),diff=Object.entries(conditions(r)).filter(([k,v])=>base[k]!==v);
   if(diff.length)throw Error("Match the displayed "+diff.map(([k])=>k+" ("+base[k]+")").join(", ")+" or clear the comparison first.");
  }
  if(list.some(x=>title(x.settings)===title(r.settings)))throw Error("Already in the comparison.");
  if(list.length===4)throw Error("Remove a strategy before adding a fifth.");
  list.push(r);render();
 }};
};
