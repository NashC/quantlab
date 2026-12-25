"use strict";
globalThis.signalMixes=function(percent){
 const codes=["SPY","AGG","BIL","GLD","EFA"];
 if(!Array.isArray(percent)||Object.keys(percent).length!==codes.length||percent.length!==codes.length||percent.some(x=>!Number.isFinite(x)||x<0||x>100)||
    Math.abs(percent.reduce((a,b)=>a+b,0)-100)>1e-8)throw Error("Enter five weights from 0 to 100 totaling 100%.");
 const custom=Object.fromEntries(codes.map((k,i)=>[k,percent[i]/100]).filter(([,x])=>x>0));
 return [["80/20 SPY/BIL",{SPY:.8,BIL:.2}],["60/40 SPY/AGG",{SPY:.6,AGG:.4}],
  ["Gold tilt",{SPY:.5,AGG:.4,GLD:.1}],["International tilt",{SPY:.4,AGG:.4,EFA:.2}],
  ["Global with gold",{SPY:.35,AGG:.35,GLD:.1,EFA:.2}],["Custom",custom]];
};
