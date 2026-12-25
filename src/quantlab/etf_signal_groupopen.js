"use strict";
globalThis.signalOpenGroup=async function(file,pack,label,active,unchanged){
 const verify=()=>{
  if(unchanged&&!unchanged())throw Error("Saved comparison changed or was removed. Reload the library.");
 };
 if(!active())throw Error("Cancelled");
 verify();
 const result=await signalGroupReplay(file,pack,label,async()=>{
  await new Promise(resolve=>setTimeout(resolve,0));
  if(!active())throw Error("Cancelled");
 });
 if(!active())throw Error("Cancelled");
 verify();
 return {result,verify};
};
