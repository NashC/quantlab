"use strict";
// Numeric returns are strict. A singleton contains an adjusted fallback. Null means stale.
globalThis.replayTargets=function(panel,orders,valuation,bp,path,allowCash=false){
 if(!Number.isFinite(bp)||bp<0||bp>100||!["strict","marked","loss"].includes(valuation))throw Error("Check valuation and cost (0–100 bp).");
 const rate=bp/10000,{days,columns,offset=0}=panel;
 let cash=0,positions=[],nav=1,peak=1,drawdown=0,total=0,squares=0,turnover=0,fees=0;
 if(!orders[days[0]])throw Error("Missing initial target.");
 for(let i=0;i<days.length;i++){
  const target=orders[days[i]]?.[1],prior=nav;
  if(i){
   // An explicitly modeled all-cash acquisition replaces the position before
   // trading. The proceeds stay idle until the next scheduled rebalance.
   const settlements=panel.cashExits?.[days[i]];
   if(settlements){
    if(!allowCash||valuation!=="strict")throw Error("Unexpected cash event.");
    for(const [code,factor] of Object.entries(settlements)){
     const held=positions.find(p=>p.code===code);
     if(!held||!Number.isFinite(factor)||factor<=0||target&&Object.hasOwn(target,code))
      throw Error("Invalid cash exit for "+code);
     cash+=held.value*factor;
     positions=positions.filter(p=>p.code!==code);
    }
   }
   nav=cash;
   for(const position of positions){
    const r=position.column[i+offset];
    if(typeof r!=="number"&&valuation==="strict")return {reason:position.code+" "+days[i]+" unpriced holding"};
    const change=typeof r==="number"?r:r!==null?r[0]:valuation==="loss"&&target&&!Object.hasOwn(target,position.code)?-1:0;
    position.value*=1+change;nav+=position.value;
   }
  }
  if(target){
   const before=nav;
   const invested=allowCash?Object.values(target).reduce((a,w)=>a+w,0):1;
   if(allowCash&&(!Number.isFinite(invested)||invested>1+1e-12||Object.values(target).some(w=>w<0)))
    throw Error("Invalid unlevered allocation.");
   const previous=new Map(positions.map(p=>[p.code,p.value]));
   const next=[];
   for(const [code,weight] of Object.entries(target)){
    const column=columns[code];
    if(column[i+offset]===null||valuation==="strict"&&typeof column[i+offset]!=="number")return {reason:code+" "+days[i]+" missing execution mark"};
    next.push({code,column,weight,old:previous.get(code)||0});
    previous.delete(code);
   }
   let exits=0;
   for(const value of previous.values())exits+=value;
   function trades(after){
    let t=exits;
    for(const p of next)t+=Math.abs(p.weight*after-p.old);
    return t;
   }
   for(let k=0;k<10;k++)nav=before-rate*trades(nav);
   const amount=trades(nav);
   if(!(nav>0)||Math.abs(nav+amount*rate-before)>1e-10)throw Error("Unfunded rebalance.");
   if(i)turnover+=amount/before;
   fees+=amount*rate;
   // Idle cash carries at par and has no separate trading fee.
   if(allowCash)cash=nav*Math.max(0,1-invested);
   positions=next;
   for(const p of positions)p.value=nav*p.weight;
  }
  if(path)path.push(nav);
  const r=nav/prior-1;
  total+=r;squares+=r*r;peak=Math.max(peak,nav);drawdown=Math.max(drawdown,1-nav/peak);
 }
 const years=(Date.parse(days.at(-1))-Date.parse(days[0]))/31557600000;
 return {cagr:nav**(1/years)-1,drawdown,turnover:turnover/(2*years),fees,nav,
  volatility:Math.sqrt(Math.max(0,squares-total*total/days.length)*252/(days.length-1))};
};
