"use strict";
globalThis.menuStudies??={};
menuStudies.years={
 title:"Calendar-year comparison",
 headers:["Year","Model return","SPY","Equal weight","vs SPY","vs equal weight"],
 render({group,find,put,label,pct,loss,delta,model,fee}){
 const r=find(model),spy=find("SPY"),equal=find("equal");
 let n=0,wins=0;
 for(let y=+r.start.slice(0,4);y<=+r.end.slice(0,4);y++){
  const key="y"+y;
  put(y,pct(r[key]),pct(spy[key]),pct(equal[key]),delta(r[key],spy[key]),delta(r[key],equal[key]));
  if(r[key]!==""&&spy[key]!==""){n++;if(+r[key]>+spy[key])wins++;}
 }
 return label(model)+" · "+(r.reason?"Blocked · "+r.reason:wins+" of "+n+" years ahead of SPY.")+(equal.reason?" Equal weight unavailable · "+equal.reason:"")+" Annual return differences are in percentage points.";
 }
};
