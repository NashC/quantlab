"use strict";
globalThis.mountFundSet=function(box,state,current,record,add,table,pct,cash){
 const {share,accounts}=record.report,[selected,equal]=accounts;
 const item={...current,record,share,selected,equal,id:record.check};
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
  const download=add("button","Download comparison JSON",box);download.type="button";
  download.onclick=async()=>{
   try{
    const bundle=await signalGroupRecord(rows);
    if(box.contains(download)&&box.isConnected&&state.rows===rows)downloadFundReport(bundle);
   }catch(e){add("p",e.message,box);}
  };
  const clear=add("button","Clear comparison",box);
  clear.type="button";clear.onclick=()=>{state.rows=[];draw();};
  const diff=signalGuideDifferences(rows[0],item);
  if(diff.length||(!present&&rows.length>=10)){
   button.disabled=true;
   add("p",diff.length?"Different "+diff.join(", ")+". Clear this group to start another.":"Comparison full. Clear the group or remove an allocation.",box);
  }
  const remove=add("select","",add("label","Remove an allocation",box));
  remove.add(new Option("Choose an allocation…",""));
  rows.forEach((v,i)=>remove.add(new Option((i+1)+" · "+v.model+" · "+pct(v.share),v.id)));
  remove.onchange=()=>{if(remove.value){state.rows=rows.filter(r=>r.id!==remove.value);draw();}};
  const first=rows[0];
  add("p","Session comparison · "+first.universe+" · "+first.start+" – "+first.end+" · "+first.frequency+" · "+first.fee_bp+" bp. In order added.",box);
  const row=table(["Rule","Strategy share","Net CAGR","Drawdown","Volatility","Turnover","Fees per $10k","End per $10k","Vs equal per $10k"],box);
  for(const r of rows){
   const v=r.selected;
   row([r.model,pct(r.share),pct(v.cagr),pct(-v.drawdown),pct(v.volatility),pct(v.turnover),cash(v.fees),cash(v.nav),r.equal.reason||cash(v.nav-r.equal.nav)]);
  }
  mountFundLimits(box,state,rows,add,table);
 }
 draw();
};
