"use strict";
const $ = selector => document.querySelector(selector);
const form = $("form");
const pct = x => (100*Number(x)).toFixed(3)+"%";
const usd = x => Number(x).toLocaleString("en-US",{style:"currency",currency:"USD"});
function cell(parent,tag,value){
  const child=document.createElement(tag);
  child.textContent=value;
  parent.append(child);
}
async function perform(payload,render){
  $("#load").disabled=$("fieldset").disabled=true;
  $("#result").hidden=true;
  $("#status").textContent="Checking local evidence…";
  try{
    const response=await fetch("/api/stock-cohorts",{method:"POST",headers:{
      "Content-Type":"application/json","X-QuantLab-Token":$('meta[name="quantlab-token"]').content
    },body:JSON.stringify(payload)});
    const data=await response.json();
    if(!response.ok) throw new Error(data.error || "Check local evidence and retry.");
    render(data);
  }catch(e){$("#status").textContent=e.message;}
  finally{$("#load").disabled=$("fieldset").disabled=false;}
}
let candidates = new Map();
function configure(){
  const symbols=candidates.get($("#date").value) || [];
  const allocation=$("#allocation");
  allocation.querySelector('[value="leader"]').disabled=symbols.length<2;
  if(symbols.length<2 && allocation.value==="leader")allocation.value="equal";
  $("#interval").disabled=symbols.length<2 || allocation.value==="leader";
  if($("#interval").disabled)$("#interval").value="0";
  const max=allocation.value==="leader"?15:20;
  $("#holding").max=max;
  if($("#holding").valueAsNumber>max)$("#holding").value=max;
  $("#weights").replaceChildren();
  $("#names").textContent="Eligible basket · "+symbols.join(", ");
  if(allocation.value==="custom")symbols.forEach((symbol,i)=>{
    const label=document.createElement("label"),input=document.createElement("input");
    label.textContent=symbol+" (%)";
    input.type="number"; input.min=0; input.max=100; input.required=true;
    input.dataset.symbol=symbol;
    input.value=Math.floor(100/symbols.length)+Number(i<100%symbols.length);
    label.append(input);
    $("#weights").append(label);
  });
  $("#result").hidden=true;
}
$("#date").onchange=$("#allocation").onchange=configure;
$("#load").onclick=()=>{
  candidates.clear();
  $("#allocation").value="equal";
  $("#interval").value="0";
  $("#holding").value=20;
  $("#cost").value=5;
  form.hidden=$("#changes").hidden=$("#calendar").hidden=true;
  $("#rows").replaceChildren();
  $("#date").replaceChildren();
  perform({action:"inventory"},({rows,events=[]})=>{
    const other=events.filter(e=>e.kind==="off_cycle");
    $("#events").replaceChildren();
    for(const e of other){
      const group=document.createElement("article");
      cell(group,"b",e.effective);
      cell(group,"strong",e.symbol);
      cell(group,"span",(e.added?"Added":"Removed")+" · Announced "+e.announced);
      $("#events").append(group);
    }
    $("#changes").hidden=!other.length;
    for(const r of rows){
      const line=document.createElement("article");
      cell(line,"b",r.effective);
      cell(line,"strong",r.state==="COMPLETE"?"Runnable":r.state);
      cell(line,"span",[r.symbols.join(", "),...r.reasons,r.effective==="2024-06-24"?"Prior pilot":""].filter(Boolean).join(" · "));
      $("#rows").append(line);
      if(r.state==="COMPLETE") $("#date").add(new Option(r.effective,r.effective));
    }
    candidates=new Map(rows.filter(r=>r.state==="COMPLETE").map(r=>[r.effective,r.symbols]));
    configure();
    const n=$("#date").length;
    form.hidden=!n;
    $("#calendar").hidden=false;
    $("#status").textContent=n+" of "+rows.length+" quarters runnable. Each result stands alone.";
  });
};
form.oninput=()=>{$("#result").hidden=true;$("#status").textContent="Run to update the comparison.";};
form.onsubmit=e=>{
  e.preventDefault();
  const effective=$("#date").value;
  const request={action:"run",effective,holding:$("#holding").valueAsNumber,cost:$("#cost").valueAsNumber};
  if($("#allocation").value==="leader")request.strategy={leader:5};
  if($("#allocation").value==="custom"){
    const weights=Object.fromEntries([...document.querySelectorAll("#weights input")].map(el=>[el.dataset.symbol,el.valueAsNumber]));
    if(Object.values(weights).reduce((a,b)=>a+b,0)!==100){
      $("#status").textContent="Weights must total 100%.";
      return;
    }
    request.strategy={weights};
  }
  const interval=Number($("#interval").value);
  if(interval){
    if(request.holding<=interval){
      $("#status").textContent="Hold longer than the rebalance interval.";
      return;
    }
    request.strategy={...request.strategy,interval};
  }
  perform(request,({receipt,result:r})=>{
    $("#resets").textContent=r.interval?
      "Rebalanced "+r.additions.fills.slice(1,-1).map(f=>f.execution).join(", ")+
      " · Rebalance fees "+usd(r.additions.reset_fees)+" · Buy and hold "+pct(r.buy_hold.net_return):"";
    $("#title").textContent=(r.sensitivity?"Sensitivity":"Fixed comparison")+(effective==="2024-06-24"?" · Prior pilot":"");
    $("#baseline").textContent="";
    if(r.equal_weight){
      const total=Object.values(r.allocation).reduce((a,b)=>a+b,0);
      const split=Object.entries(r.allocation).map(([s,w])=>s+" "+pct(w/total)).join(" · ");
      $("#baseline").textContent=split+" · Equal weight over the same dates returned "+pct(r.equal_weight.net_return);
    }
    $("#timing").textContent="Decision "+r.days[0]+" · Buy "+r.days[1]+" · Sell "+r.days.at(-1);
    $("tbody").replaceChildren();
    for(const [label,key,format] of [["Final cash","ending_cash",usd],["Net return","net_return",pct],["Max drawdown","drawdown",pct],["Buy fee","buy_fee",usd],["Sell fee","sell_fee",usd]]){
      const tr=document.createElement("tr");
      cell(tr,"th",label);
      for(const a of [r.additions,r.benchmark])cell(tr,"td",format(a[key]));
      $("tbody").append(tr);
    }
    if(r.additions.ending_nav!==undefined){
      const tr=document.createElement("tr");
      cell(tr,"th","Final value");
      cell(tr,"td",usd(r.additions.ending_nav));
      cell(tr,"td",usd(r.benchmark.ending_cash));
      $("tbody").append(tr);
    }
    $("#claims").textContent=(r.additions.receivables||[]).map(c=>
      c.event.security_id+" · "+usd(c.amount)+" due "+c.event.settlement+" included in value, excluded from cash").join(" · ");
    $("#spread").textContent="Net return difference vs SPY · "+(100*r.difference).toFixed(3)+" percentage points";
    $("#receipt").textContent="Local receipt · "+receipt;
    $("#result").hidden=false;
    $("#status").textContent="Saved and replayed locally.";
  });
};
