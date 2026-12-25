"use strict";
globalThis.verifySignal=async function(file,pack){
 if(!file||file.size>4096)throw Error("Choose a small QuantLab experiment JSON file.");
 let saved;
 try{saved=JSON.parse(await file.text());}catch{throw Error("Unreadable experiment JSON.");}
 const exact=(obj,keys)=>obj&&typeof obj==="object"&&!Array.isArray(obj)&&
  Object.keys(obj).length===keys.split(" ").length&&keys.split(" ").every(k=>Object.hasOwn(obj,k));
 const scoped=saved?.version===3,portfolio=saved?.version===2||(scoped&&Object.hasOwn(saved,"portfolio"));
 if(!exact(saved,"version data menu valuation bp settings check"+(scoped?" subset":"")+(portfolio?" portfolio":""))||
    (portfolio?!exact(saved.portfolio,"cap blend custom"):!scoped&&saved.version!==1)||
    typeof saved.check!=="string"||!/^[a-f0-9]{64}$/.test(saved.check)||saved.data!==signalDataHash||typeof saved.menu!=="string"||!Object.hasOwn(pack.menus,saved.menu)||
    !exact(saved.settings,"rule frequency lookback skip count buffer start end"))
  throw Error("Use a version 1, 2 or 3 experiment for the loaded discovery file.");
 const {menu,valuation,bp}=saved,m=pack.menus[menu],p=pack.panels[m.period];
 const {rule,frequency,lookback,skip,count,buffer,start,end}=saved.settings;
 const settings={rule,frequency,lookback,skip,count,buffer,start,end};
 const last=p.days.indexOf(end);
 if(last<0||last<p.days.length-1&&p.days[last+1].slice(0,7)===end.slice(0,7)||
    rule==="volatility"&&skip!==0)throw Error("Invalid experiment dates or skip.");
 const scope=signalRestoreScope(saved,m);
 const plan=signalTargets(p,scope.menu,settings);
 const results=compareSignals(p,plan,valuation,bp);
 const run={subset:scope.subset,menu,valuation,bp,settings,targets:plan.targets,results,days:p.days.slice(plan.from,plan.to+1)};
 if(portfolio)run.recipe=signalRecipe(p,m,run,saved.portfolio);
 if((await signalRecord(run)).check!==saved.check)throw Error("Replay mismatch. Settings or computed results changed.");
 return run;
};
