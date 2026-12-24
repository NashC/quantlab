"use strict";
// Difference in CAGR drag, expressed as a fraction like the net gap.
globalThis.signalFriction=function(a,b){
 if(![a?.cagr,b?.cagr,a?.drag,b?.drag].every(Number.isFinite))return null;
 const net=a.cagr-b.cagr,cost=(a.drag-b.drag)/10000;
 return {net,cost,gross:net-cost,strategyDrag:a.drag/10000,benchmarkDrag:b.drag/10000};
};
