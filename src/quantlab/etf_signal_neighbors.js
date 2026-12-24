"use strict";
// Immediate neighbors differ on only one sorted axis. Never bridge a blocked cell.
globalThis.signalNeighbors=function(rows){
 return rows.map(row=>{
  const near=[];
  for(const [axis,fixed] of [["lookback","count"],["count","lookback"]]){
   const line=rows.filter(r=>r.s[fixed]===row.s[fixed]).sort((a,b)=>a.s[axis]-b.s[axis]);
   const i=line.indexOf(row);
   near.push(...[line[i-1],line[i+1]].filter(Boolean));
  }
  const valid=near.filter(r=>Number.isFinite(r.net.cagr));
  const complete=Number.isFinite(row.net.cagr)&&near.length>0&&near.length===valid.length;
  const changes=complete?near.map(r=>r.net.cagr-row.net.cagr):[];
  return {...row,coverage:valid.length+"/"+near.length,
   minChange:complete?Math.min(...changes):null,maxChange:complete?Math.max(...changes):null,
   floor:complete&&[row,...near].every(r=>Number.isFinite(r.high?.cagr))?
    Math.min(...[row,...near].map(r=>r.high.cagr)):null};
 });
};
