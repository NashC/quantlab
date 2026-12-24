"use strict";
// Hold the original training winner fixed and change only the correlation rule.
globalThis.signalCorrelationGrid=function(panel,plan,ranking,fold){
 const {count,buffer}=fold.winner;
 const grid=[];
 for(const sessions of [42,63,126])for(const limit of [.7,.8,.9]){
  const row={name:sessions+" sessions · "+limit.toFixed(2),sessions,limit,orders:{}};
  grid.push(row);
  let prior=new Set();
  for(const [fill,[signal]] of Object.entries(plan.targets)){
   const accept=signalCorrelationFilter(panel,panel.days.indexOf(fill),sessions,limit);
   const scores=ranking.get(fill),picked=[];
   const keep=buffer?scores.slice(0,count+buffer).filter(r=>prior.has(r.code)):[];
   for(const {code} of [...keep,...scores]){
    if(!picked.includes(code)&&accept(code,picked))picked.push(code);
    if(picked.length===count)break;
   }
   if(picked.length<count){
    row.reason="Insufficient eligible funds on "+fill;delete row.orders;break;
   }
   prior=new Set(picked);
   row.orders[fill]=[signal,Object.fromEntries(picked.map(k=>[k,1/count]))];
  }
 }
 return grid;
};
