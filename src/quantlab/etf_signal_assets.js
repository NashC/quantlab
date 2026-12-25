"use strict";
globalThis.signalSearchBaskets=Object.freeze({
 balanced:["Multi-asset","SPY EFA EEM IEF TLT TIP LQD HYG GLD DBC VNQ BIL"],
 fixedIncome:["Treasuries and credit","SHY IEF TLT TIP LQD HYG AGG BIL"],
 realAssets:["Real assets and inflation protection","GLD SLV DBC VNQ TIP"]
});
globalThis.signalSearchUniverse=function(pack,key){
 if(key==="joined")return signalSectorHistory(pack);
 const list=signalBasketList(key);
 if(list){
  const {panel,menu}=signalWindowData(pack,key);
  const counts={};
  for(const d of Object.keys(menu.counts)){
   counts[d]=Object.keys(menu.targets.equal[d][1]).length;
   if(!counts[d])throw Error("No eligible basket members on "+d+".");
  }
  return {panel,menu:{...menu,counts}};
 }
 const basket=Object.hasOwn(signalSearchBaskets,key)&&signalSearchBaskets[key];
 const source=basket?"broad":key;
 if(!Object.hasOwn(pack.menus,source))throw Error("Unknown search universe.");
 const base=pack.menus[source],menu=basket?signalSubset(base,basket[1]).menu:base;
 if(basket){
  const counts={};
  for(const day of Object.keys(base.counts)){
   const weights=menu.targets.equal[day]?.[1];
   counts[day]=weights?Object.keys(weights).length:0;
   if(!counts[day])throw Error("No eligible basket members on "+day+".");
  }
  menu.counts=counts;
 }
 return {panel:pack.panels[base.period],menu};
};
