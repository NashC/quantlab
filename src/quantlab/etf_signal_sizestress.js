"use strict";
globalThis.signalSizeStress=function(sample,orders,passive,bp,net,equal){
 const rate=Math.min(100,bp+10);
 const selected=rate===bp?net:replayTargets(sample,orders,"strict",rate);
 const benchmark=rate===bp?equal:replayTargets(sample,passive,"strict",rate);
 const reason=net.reason||equal.reason||selected.reason||benchmark.reason;
 if(reason)return {rate,reason};
 const base=net.nav-equal.nav,edge=selected.nav-benchmark.nav;
 return {rate,base,edge,delta:edge-base,cost:net.nav-selected.nav,drawdown:selected.drawdown};
};
