"use strict";
globalThis.signalValidateFundPlan=function(panel,plan){
 const days=panel.days.slice(plan.from,plan.to+1);
 const sample={days,columns:panel.columns,offset:plan.from};
 const fills=Object.keys(plan.targets);
 if(days.length<2||days.at(-1)>"2020-12-31"||days.some((d,i)=>i&&d<=days[i-1])||
    !fills.includes(days[0])||fills.length!==Object.keys(plan.equal).length)
  throw Error("Expected matching evaluation dates and fills.");
 for(const date of fills){
  const i=days.indexOf(date),[signal,target]=plan.targets[date],equal=plan.equal[date];
  const prior=panel.days[plan.from+i-1];
  if(i<0||!equal||signal!==equal[0]||typeof signal!=="string"||signal>=date||(prior&&prior!==signal))
   throw Error("Mismatched passive signal on "+date);
  const weights=Object.values(equal[1]);
  if(!weights.length||weights.some(w=>!Number.isFinite(w)||Math.abs(w-1/weights.length)>1e-10)||
     Object.keys(target).some(k=>!Object.hasOwn(equal[1],k)))
   throw Error("Invalid equal-weight control on "+date);
 }
 return sample;
};
globalThis.signalFundControl=function(panel,plan,share,bp,paths){
 const sample=signalValidateFundPlan(panel,plan),{days}=sample;
 const accounts=[];
 for(const [model,targets,fraction] of [["Selected",plan.targets,share],["Equal universe",plan.equal,share],["SPY",plan.targets,0]]){
  const orders=signalFundOrders(targets,days[0],fraction);
  const path=[],net=replayTargets(sample,orders,"strict",bp,path);
  const ledger=model==="Selected"&&!net.reason?signalFundLedger(sample,orders,path,net,bp):null;
  paths?.push(path);
  accounts.push({model,start:days[0],end:days.at(-1),fee_bp:bp,...net,ledger});
 }
 return accounts;
};
