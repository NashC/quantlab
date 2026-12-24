"use strict";
// Full-window descriptive ranking only. Do not feed into chronological selection.
globalThis.signalRanking=function(cells){
 const eligible=cells.filter(r=>Number.isFinite(r.floor));
 eligible.sort((a,b)=>b.floor-a.floor||a.net.drawdown-b.net.drawdown||
  a.s.lookback-b.s.lookback||a.s.count-b.s.count);
 return [...eligible,...cells.filter(r=>!Number.isFinite(r.floor))].map((r,i)=>
  ({...r,rank:i<eligible.length?i+1:null}));
};
