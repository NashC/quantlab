"use strict";
globalThis.signalBasketReview=function(pack,text,looks,sizes,frequency){
 const key=signalBasketKey(text),base=pack.menus.broad,panel=pack.panels[base.period];
 const {menu}=signalSubset(base,key.slice(5));
 const empty=Object.keys(menu.counts).sort().find(d=>!Object.keys(menu.targets.equal[d][1]).length);
 const grid=signalGrid({rule:"momentum",frequency,buffer:0,skip:0},looks,sizes);
 const warm=Math.max(...grid.map(s=>s.lookback));
 const times=Object.keys(menu.counts).sort().map(d=>panel.days.indexOf(d)).filter(i=>i>=warm&&
  (frequency==="monthly"||Number(panel.days[i].slice(5,7))%3===1));
 const rows=grid.map(s=>({...s,minimum:Infinity,blocked:0,first:null}));
 for(const i of times){
  const day=panel.days[i],members=Object.keys(menu.targets.equal[day][1]);
  const valid=new Map();
  for(const row of rows){
   const n=row.lookback;
   if(!valid.has(n))valid.set(n,members.filter(k=>{
    const col=panel.columns[k];
    if(!col)return false;
    for(let j=i-n;j<i;j++)if(!Number.isFinite(col[j])||col[j]<=-1)return false;
    return true;
   }).length);
   const count=valid.get(n);
   row.minimum=Math.min(row.minimum,count);
   if(count<row.count){row.blocked++;row.first??=day;}
  }
 }
 return {menu,rows,empty,decisions:times.length};
};
