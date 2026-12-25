"use strict";
globalThis.signalReadiness=function(panel,menu,s){
 const i=panel.days.indexOf(s.start),item=menu.targets.equal[s.start];
 if(!Number.isInteger(s.lookback)||s.lookback<2||s.lookback>252||i<s.lookback||item?.[0]!==panel.days[i-1])throw Error("Choose a scheduled fill with enough history.");
 const members=item[1],ready=[],blocked=[];
 for(const k of Object.keys(members).sort()){
  const x=panel.columns[k];
  const score=s.rule==="momentum"?signalMomentum(x,i,s.lookback,s.skip):signalVolatility(x,i,s.lookback);
  (Number.isFinite(score)?ready:blocked).push(k);
 }
 return {prior:item[0],ready,blocked,absent:(menu.requested||[]).filter(k=>!Object.hasOwn(members,k))};
};
globalThis.mountSignalReadiness=function(root,context){
 root.innerHTML='<details><summary>Inspect the first decision</summary><p>Eligibility uses the previous close and the selected lookback. It does not check future returns or guarantee a fill. A list chosen today can introduce hindsight bias.</p><label>Filter symbols<input type="search" maxlength="24"></label><div role="status"></div></details>';
 const details=root.querySelector("details"),field=root.querySelector("input"),out=root.querySelector("div");
 function draw(){
  out.replaceChildren();
  if(!details.open)return;
  try{
   const {panel,menu,settings}=context(),r=signalReadiness(panel,menu,settings);
   out.textContent=r.prior+" · "+r.ready.length+" scored · "+r.blocked.length+" with missing history · "+r.absent.length+" outside dated membership";
   if(r.ready.length<settings.count)out.textContent+=" · Need "+settings.count+" scores for this run.";
   for(const [name,group] of [["Scored",r.ready],["Missing history",r.blocked],["Outside dated membership",r.absent]]){
    const p=document.createElement("p"),shown=group.filter(k=>k.startsWith(field.value.trim().toUpperCase()));
    p.textContent=name+" ("+shown.length+") · "+shown.join(", ");out.append(p);
   }
  }catch(e){out.textContent=e.message;}
 }
 details.ontoggle=field.oninput=draw;
 return draw;
};
