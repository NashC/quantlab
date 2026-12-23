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
$("#load").onclick=()=>{
  form.hidden=$("#calendar").hidden=true;
  $("#rows").replaceChildren();
  $("#date").replaceChildren();
  perform({action:"inventory"},({rows})=>{
    for(const r of rows){
      const line=document.createElement("article");
      cell(line,"b",r.effective);
      cell(line,"strong",r.state==="COMPLETE"?"Runnable":r.state);
      cell(line,"span",[r.symbols.join(", "),...r.reasons,r.effective==="2024-06-24"?"Prior pilot":""].filter(Boolean).join(" · "));
      $("#rows").append(line);
      if(r.state==="COMPLETE") $("#date").add(new Option(r.effective,r.effective));
    }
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
  perform({action:"run",effective,holding:$("#holding").valueAsNumber,cost:$("#cost").valueAsNumber},({receipt,result:r})=>{
    $("#title").textContent=(r.sensitivity?"Sensitivity":"Fixed comparison")+(effective==="2024-06-24"?" · Prior pilot":"");
    $("#timing").textContent="Buy "+r.days[1]+" · Sell "+r.days.at(-1);
    $("tbody").replaceChildren();
    for(const [label,key,format] of [["Final cash","ending_cash",usd],["Net return","net_return",pct],["Max drawdown","drawdown",pct],["Buy fee","buy_fee",usd],["Sell fee","sell_fee",usd]]){
      const tr=document.createElement("tr");
      cell(tr,"th",label);
      for(const a of [r.additions,r.benchmark])cell(tr,"td",format(a[key]));
      $("tbody").append(tr);
    }
    $("#spread").textContent="Net return difference vs SPY · "+(100*r.difference).toFixed(3)+" percentage points";
    $("#receipt").textContent="Local receipt · "+receipt;
    $("#result").hidden=false;
    $("#status").textContent="Saved and replayed locally.";
  });
};
