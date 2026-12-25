"use strict";
globalThis.signalFundIntervals=function(panel,plan,history){
 const {paths,accounts,days}=history;
 return accounts.map((account,i)=>{
  if(account.reason)return {model:account.model,reason:account.reason};
  const e=signalEpisodes({panel,from:plan.from,to:plan.to},{},paths[i]);
  if(!e.trough)return {model:account.model,reason:"No decline"};
  const high=e.peak==="Entry capital"?-1:days.indexOf(e.peak),low=days.indexOf(e.trough);
  const returns=paths.map((p,j)=>accounts[j].reason?null:p[low]/(high<0?1:p[high])-1);
  if(Math.abs(returns[i]+account.drawdown)>1e-9)throw Error("Drawdown window mismatch.");
  return {model:account.model,high,low,peak:e.peak,trough:e.trough,depth:e.depth,recovered:e.recovered,returns};
 });
};
