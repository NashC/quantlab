"use strict";
globalThis.signalProfile=function({share,window,cap}){
 if(!Number.isFinite(share)||share<0||share>1||!Number.isInteger(window)||window<2||window>252||
    !Number.isFinite(cap)||cap<.0001||cap>1)throw Error("Check weighting share, risk sessions and cap.");
 return {share,window,cap};
};
// Store a portable recipe only. Daily paths and imported snapshots stay outside storage.
globalThis.signalProfileRecord=async function(run,profile){
 const {subset,menu,settings,bp,valuation,results,targets}=run;
 const signal=await signalRecord({subset,menu,settings,bp,valuation,results,targets});
 return {version:1,signal,weighting:signalProfile(profile)};
};
globalThis.signalProfileRead=async function(recipe,pack){
 if(recipe?.version!==1||!recipe.signal||!recipe.weighting)throw Error("Choose a saved weighting configuration.");
 const run=await verifySignal(new Blob([JSON.stringify(recipe.signal)]),pack);
 const profile=signalProfile(recipe.weighting);
 const rebuilt=await signalProfileRecord(run,profile);
 if(JSON.stringify(rebuilt)!==JSON.stringify(recipe))throw Error("Configuration mismatch.");
 return {run,profile};
};
