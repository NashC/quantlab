"use strict";
globalThis.signalSearchBaskets=Object.freeze({
 balanced:["Multi-asset","SPY EFA EEM IEF TLT TIP LQD HYG GLD DBC VNQ BIL"],
 fixedIncome:["Treasuries and credit","SHY IEF TLT TIP LQD HYG AGG BIL"],
 realAssets:["Real assets and inflation protection","GLD SLV DBC VNQ TIP"]
});
globalThis.signalSearchUniverse=function(pack,key){
 if(key==="joined")return signalSectorHistory(pack);
 const basket=Object.hasOwn(signalSearchBaskets,key)&&signalSearchBaskets[key];
 const source=basket?"broad":key;
 if(!Object.hasOwn(pack.menus,source))throw Error("Unknown search universe.");
 const base=pack.menus[source],menu=basket?signalSubset(base,basket[1]).menu:base;
 return {panel:pack.panels[base.period],menu};
};
