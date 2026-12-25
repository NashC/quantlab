"use strict";
globalThis.signalDatedPeers=function(plan,requested){
 return plan.decisions.map(d=>{
  const members=plan.equal[d.fill][1];
  const absent=requested?.filter(k=>!Object.hasOwn(members,k))||[];
  if(plan.equal[d.fill][0]!==d.signal||!Number.isInteger(d.valid)||d.valid<d.selected.length||
     Object.keys(members).length!==d.eligible||d.valid>d.eligible||
     d.selected.some(s=>!(members[s.code]>0))||
     (requested&&d.eligible+absent.length!==requested.length))
   throw Error("Membership does not reconcile on "+d.fill);
  return {date:d.fill,eligible:d.eligible,valid:d.valid,missing:d.eligible-d.valid,absent};
 });
};
