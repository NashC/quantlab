"use strict";
// Difference in CAGR drag, expressed as a fraction like the net gap.
globalThis.signalFriction=function(a,b){
 if(!Number.isFinite(a?.drag)||!Number.isFinite(b?.drag))return null;
 const net=a.cagr-b.cagr,cost=(a.drag-b.drag)/10000;
 return {net,cost,gross:net-cost};
};
