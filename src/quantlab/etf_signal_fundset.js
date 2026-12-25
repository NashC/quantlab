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
  const save=add("button","Save comparison in browser",box);save.type="button";
  const saved=add("span","",box);
  save.onclick=async()=>{
   try{
    const bundle=await signalGroupRecord(rows);
    if(!save.isConnected||state.rows!==rows)return;
    state.save(bundle);
    save.textContent="Save comparison again";
    saved.textContent="Comparison saved";
   }catch(e){add("p",e.message,box);}
  };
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
  add("p","Session comparison · "+first.universe+" · "+first.start+" – "+first.end+" · "+first.frequency+" · "+first.fee_bp+" bp. Sorting and filtering affect only the table and CSV. Limits, JSON and browser saves use the whole group.",box);
  const filter=add("input","",add("label","Filter by rule, share or ID",box));filter.type="search";
  const order=add("select","",add("label","Order comparisons",box));
  for(const [key,title] of Object.entries({added:"Order added",cagr:"Highest net CAGR",drawdown:"Smallest drawdown",volatility:"Lowest volatility",turnover:"Lowest turnover"}))
   order.add(new Option(title,key));
  const csv=add("button","Download visible comparisons CSV",box);csv.type="button";
  const view=add("div","",box);
  filter.oninput=order.onchange=render;
  function render(){
   view.replaceChildren();
   const shown=signalGroupView(rows,order.value,filter.value);
   add("p",shown.length+" of "+rows.length+" allocations shown. Dollar values per initial $10k.",view);
   csv.disabled=!shown.length;
   csv.onclick=()=>{
    try{downloadSizeCSV(signalGroupCSV(shown),shown[0].id,"comparison");}
    catch(e){add("p",e.message,view);}
   };
   const row=table(["Rule","Strategy share","Net CAGR","Drawdown","Volatility","Turnover","Fees per $10k","End per $10k","Vs equal per $10k","Allocation ID"],view);
   for(const r of shown){
    const v=r.selected;
    row([r.model,pct(r.share),pct(v.cagr),pct(-v.drawdown),pct(v.volatility),pct(v.turnover),cash(v.fees),cash(v.nav),r.equal.reason||cash(v.nav-r.equal.nav),r.id.slice(0,12)]);
   }
  }
  render();
  mountFundLimits(box,state,rows,add,table);
 }
 draw();
};
