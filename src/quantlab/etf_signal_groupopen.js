"use strict";
globalThis.signalOpenGroup=async function(file,pack,label,active,unchanged){
 const verify=()=>{
  if(unchanged&&!unchanged())throw Error("Saved comparison changed or was removed. Reload the library.");
 };
 if(!active())throw Error("Cancelled");
 verify();
 let steps=0;
 const result=await signalGroupReplay(file,pack,label,async()=>{
  await new Promise(resolve=>setTimeout(resolve,0));
  if(!active())throw Error("Cancelled");
  if(unchanged&&++steps%16===0)verify();
 });
 if(!active())throw Error("Cancelled");
 verify();
 return {result,verify};
};
