"use strict";
globalThis.signalFundRecovery=function(panel,plan,path,net){
 const episode=signalEpisodes({panel,from:plan.from,to:plan.to},{},path);
 if(!episode||Math.abs(episode.depth-net.drawdown)>1e-10)throw Error("Drawdown failed to reconcile.");
 const {peak,trough,depth,recovered,elapsed}=episode;
 return {peak,trough,depth,recovered,elapsed};
};
