"use strict";
globalThis.signalSizeStress=function(sample,orders,passive,bp,net,equal){
 const rate=Math.min(100,bp+10);
 const selected=rate===bp?net:replayTargets(sample,orders,"strict",rate);
 const benchmark=rate===bp?equal:replayTargets(sample,passive,"strict",rate);
 const reason=net.reason||equal.reason||selected.reason||benchmark.reason;
 if(reason)return {rate,reason};
 const base=net.nav-equal.nav,edge=selected.nav-benchmark.nav;
 const cost=net.nav-selected.nav,passiveCost=equal.nav-benchmark.nav;
 if(![base,edge,cost,passiveCost,selected.drawdown].every(Number.isFinite)||
    Math.abs(edge-base+cost-passiveCost)>1e-10)throw Error("Stress results do not reconcile.");
 return {rate,base,edge,delta:edge-base,cost,passiveCost,drawdown:selected.drawdown};
};
