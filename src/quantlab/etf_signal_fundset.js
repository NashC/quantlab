"use strict";
globalThis.mountFundSet=function(box,state,current,record,add,table,pct,cash){
 const {share,accounts}=record.report,[selected,equal]=accounts;
 const item={...current,share,selected,equal,id:record.check};
 function draw(){
  box.replaceChildren();
  const rows=state.rows;
  const present=rows.some(r=>r.id===item.id);
  const button=add("button",present?"Remove from comparison":"Add to comparison",box);
  button.type="button";
  button.onclick=()=>{
   state.rows=present?rows.filter(r=>r.id!==item.id):[...rows,item];
   draw();
  };
  if(!rows.length)return;
  const clear=add("button","Clear comparison",box);
  clear.type="button";clear.onclick=()=>{state.rows=[];draw();};
  const diff=signalGuideDifferences(rows[0],item);
  if(diff.length||(!present&&rows.length>=10)){
   button.disabled=true;
   add("p",diff.length?"Different "+diff.join(", ")+". Clear this group to start another.":"Comparison full. Clear the group or remove an allocation.",box);
  }
  const first=rows[0];
  add("p","Session comparison · "+first.universe+" · "+first.start+" – "+first.end+" · "+first.frequency+" · "+first.fee_bp+" bp. In order added.",box);
  const row=table(["Rule","Strategy share","Net CAGR","Drawdown","Volatility","Fees per $10k","End per $10k","Vs equal per $10k"],box);
  for(const r of rows){
   const v=r.selected;
   row([r.model,pct(r.share),pct(v.cagr),pct(-v.drawdown),pct(v.volatility),cash(v.fees),cash(v.nav),r.equal.reason||cash(v.nav-r.equal.nav)]);
  }
 }
 draw();
};
