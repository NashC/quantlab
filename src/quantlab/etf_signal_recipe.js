"use strict";
globalThis.signalRecipe=function(panel,menu,run,config){
 const {cap,blend,custom}=config;
 if(Object.keys(config).sort().join(",")!=="blend,cap,custom"||!Number.isFinite(cap)||cap<.25||cap>1||
    !Number.isFinite(blend)||blend<0||blend>1||typeof custom!=="string"||custom.length>300)
  throw Error("Check the saved portfolio settings.");
 const {days,valuation,bp}=run;
 const {orders,last}=signalFunded(panel,menu,run,cap,blend);
 const net=replayTargets({days,columns:panel.columns,offset:panel.days.indexOf(days[0])},orders,valuation,bp,[]);
 if(net.reason)throw Error(net.reason);
 const basket=custom?signalBasket(panel,menu,run,signalCustom(custom)):null;
 if(basket?.reason)throw Error(basket.reason);
 return {config:{cap,blend,custom},net,basket,orders,last};
};
