"use strict";
globalThis.mountMenuStudy=function(root){
 root.innerHTML=`<details><summary>ETF strategy research · compare five universes</summary>
 <p>Open Worker 3’s ETF_COMPARISON.csv (36e328f). The 420 saved results cover 14 models, two trading costs and three valuation methods. These overlapping historical comparisons use retrospective screening. Broad menus include notes, trusts and overlapping exposures.</p>
 <label>Local comparison file<input type="file" accept=".csv" id="menuFile" autocomplete="off"></label>
 <button type="button" id="menuClear">Clear comparison</button><p id="menuStatus" role="status"></p>
 <div id="menuView" hidden>
 <label>Research question<select id="menuQuestion"></select></label>
 <label>Universe and dates<select id="menuUniverse"></select></label>
 <div class="grid">
 <label>Cost per side<select id="menuFee"><option value="5">5 bp</option><option value="15">15 bp</option></select></label>
 <label>Valuation<select id="menuValue"><option value="strict">Strict</option><option value="marked">Marked</option><option value="loss">Stale exit loss</option></select></label></div>
 <label>Model<select id="menuModel"></select></label>
 <p id="menuNote" class="callout"></p>
 <div class="scroll"><table><thead><tr id="menuHead"></tr></thead><tbody id="menuRows"></tbody></table></div>
 <p><small>Strict results stay blank when holdings lack prices. Dashes indicate unavailable values. Risk matching uses prior estimates. The three matched-risk models and the combined pair have separate risk targets. This report does not change backtest eligibility.</small></p>
 </div></details>`;
 const el=k=>root.querySelector("#menu"+k);
 const models={SPY:"SPY",equal:"Equal weight",momentum:"Monthly momentum",buffer:"Buffered monthly",quarterly:"Quarterly momentum",quarter_buffer:"Buffered quarterly",low_vol:"Low volatility",risk_low:"Matched low volatility",risk_spy:"Matched SPY",risk_equal:"Matched equal weight",combined:"Combined",balanced:"Half SPY and reserve",mix_risk:"Combined at matched risk",mix_passive:"SPY at combined risk"};
 const menus={sectors:"Nine sectors",earlier:"Earlier sectors",liquid:"Liquid 100",broad:"Broad basket",exposure_check:"Broad without GBTC and BDCL · post hoc"};
 mountLocalReplay(document.getElementById("localPanel"),menus,models);
 const label=k=>models[k];
 for(const [k,v] of Object.entries(menuStudies))el("Question").add(new Option(v.title,k));
 for(const [k,v] of Object.entries(models))el("Model").add(new Option(v,k));
 const pct=x=>x===""?"—":(100*x).toFixed(2)+"%";
 const loss=x=>x===""?"—":pct(-x);
 const delta=(a,b,scale=100)=>a===""||b===""?"—":((a-b)*scale).toFixed(2)+(scale===100?" pp":"");
 let revision=0,rows=[];
 function clear(){
  revision++;rows=[];el("File").value="";el("View").hidden=true;
  for(const k of ["Head","Rows","Status","Note","Universe"])el(k).replaceChildren();
  for(const k of ["Question","Model","Fee","Value"])el(k).selectedIndex=0;
 }
 function render(){
  const key=el("Question").value,study=menuStudies[key];
  el("Fee").parentNode.hidden=key==="fees";
  el("Value").parentNode.hidden=key==="valuation";
  el("Model").parentNode.hidden=key!=="years";
  const [menu,start,end]=el("Universe").value.split("|");
  const fee=el("Fee").value,valuation=el("Value").value,model=el("Model").value;
  const sample=rows.filter(r=>r.menu===menu&&r.start===start&&r.end===end);
  const find=(m,f=fee,v=valuation)=>sample.find(r=>r.model===m&&r.fee_bp===f&&r.valuation===v);
  const group=Object.keys(models).map(m=>find(m));
  el("Head").replaceChildren();el("Rows").replaceChildren();
  for(const title of study.headers){
   const th=document.createElement("th");th.textContent=title;el("Head").append(th);
  }
  function put(...cells){
   const tr=el("Rows").insertRow();
   for(const value of cells)tr.insertCell().textContent=value;
  }
  el("Note").textContent=study.render({group,find,put,label,pct,loss,delta,model,fee});
 }
 el("View").onchange=render;
 el("Clear").onclick=clear;
 el("File").onchange=async()=>{
  const file=el("File").files[0];clear();
  const id=revision;
  if(!file)return;
  try{
   if(file.size>1000000)throw Error("Select the original ETF comparison CSV.");
   const bytes=await file.arrayBuffer();
   const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),n=>n.toString(16).padStart(2,"0")).join("");
   if(id!==revision)return;
   if(hash!=="214f6e9cd3be8515855912be38a22a03b09ba1e7d0129b0e4284ca3b333c5b0b")
    throw Error("Select the unchanged ETF_COMPARISON.csv from revision 36e328f.");
   // Only the fingerprinted, unquoted file reaches this parser.
   const [header,...lines]=new TextDecoder().decode(bytes).trim().split(/\r?\n/);
   const fields=header.split(",");
   rows=lines.map(line=>{
    const cells=line.split(",");
    return Object.fromEntries(fields.map((k,i)=>[k,cells[i]]));
   });
   for(const item of new Set(rows.map(r=>[r.menu,r.start,r.end].join("|")))){
    const [menu,start,end]=item.split("|");
    el("Universe").add(new Option(menus[menu]+" · "+start+" – "+end,item));
   }
   render();el("View").hidden=false;
   el("Status").textContent=rows.length+" saved results · "+rows.filter(r=>r.reason).length+" strict comparisons blocked · file stays in this tab";
  }catch(e){if(id===revision){clear();el("Status").textContent=e.message;}}
 };
};
