"use strict";
globalThis.signalFundEdge=function(panel,plan,share,accounts){
 if(accounts.slice(0,2).some(a=>a.reason))return null;
 const [a,b]=accounts,[x,y]=signalFundControl(panel,plan,share,0);
 if(x.reason||y.reason)return null;
 const gross=x.nav-y.nav,selected=x.nav-a.nav,equal=y.nav-b.nav,net=a.nav-b.nav;
 if(![gross,selected,equal,net].every(Number.isFinite)||Math.abs(gross-selected+equal-net)>1e-10)throw Error("Comparison failed to reconcile.");
 return {gross,selected,equal,net};
};
