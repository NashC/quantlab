"use strict";
// Request only experiment IDs. Never send the portfolio or thresholds.
globalThis.loadMatched=async function(rows,request){
 if(!Array.isArray(rows)||rows.length<2||rows.length>4||new Set(rows.map(r=>r.id)).size!==rows.length)
  throw Error("Choose two to four distinct saved experiments.");
 const first=rows[0],items=[];
 if(first.end>"2020-12-31")throw Error("Use discovery dates ending by December 2020.");
 const same=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i]);
 if(!discoverySessions(first.days))throw Error("Check for missing or invalid XNYS sessions in the discovery period.");
 for(const r of rows){
  if(["start","end","matrix","universe","fee","delay","frequency","benchmark"].some(k=>r[k]!==first[k]))
   throw Error("Use identical dates, funds, matrix, benchmark and trading assumptions.");
  if(!same(r.days,first.days))throw Error("Saved trading sessions differ.");
 }
 for(const r of rows){
  const input=await request({action:"impact",id:r.id});
  if(input.fee_bp!==r.fee||!same(input.days,first.days)||!same(input.strategy,r.wealth)||
     input.days.at(-1)>"2020-12-31")throw Error("Saved dates, costs or wealth changed.");
  if(items.length){
   const ref=items[0].input;
   if(input.entry!==ref.entry||!same(input.symbols,ref.symbols)||!same(input.columns,ref.columns))
    throw Error("Holdings histories or entry dates differ.");
   input.columns=ref.columns;
  }
  items.push({passive:r.passive,benchmark:r.benchmark,name:r.name+" · "+r.id.slice(0,10),input});
 }
 return items;
};
