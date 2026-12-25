"use strict";
globalThis.signalFundCosts=function(sample,orders,bp,net){
 const high=Math.min(100,bp+10);
 function run(rate){
  if(rate===bp)return net;
  const result=replayTargets(sample,orders,"strict",rate);
  if(result.reason)throw Error(result.reason);
  return result;
 }
 const gross=run(0),stress=run(high);
 return {gross:gross.nav,base:net.nav,high,stress:stress.nav,drag:gross.nav-net.nav,extra:net.nav-stress.nav};
};
