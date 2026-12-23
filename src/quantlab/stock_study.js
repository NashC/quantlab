"use strict";
const $=q=>document.querySelector(q);
const usd=x=>Number(x).toLocaleString("en-US",{style:"currency",currency:"USD"});
const pct=x=>(100*Number(x)).toFixed(2)+"%";
const study=$("#study"),key=$("#key"),statusLine=$("#status"),results=$("#results");
let series=[];
function chart(){
  if(results.hidden||!series.length)return;
  const el=$("canvas"),w=el.clientWidth,h=el.clientHeight,ratio=devicePixelRatio;
  el.width=w*ratio;el.height=h*ratio;
  const ctx=el.getContext("2d");
  ctx.scale(ratio,ratio);
  ctx.font="12px system-ui";
  const values=series.flat(),lo=Math.min(...values)-1,hi=Math.max(...values)+1;
  const style=getComputedStyle(document.documentElement);
  ctx.fillStyle=getComputedStyle(document.body).color;
  for(let j=0;j<=4;j++){
    const y=12+j*(h-24)/4;
    ctx.fillText("$"+Math.round(hi-j*(hi-lo)/4).toLocaleString("en-US"),0,y+4);
    ctx.strokeStyle=style.getPropertyValue("--line");ctx.beginPath();ctx.moveTo(68,y);ctx.lineTo(w,y);ctx.stroke();
  }
  series.forEach((path,j)=>{
    const color=style.getPropertyValue(["--ink","--two","--three"][j]);
    document.querySelectorAll("thead tr:first-child th")[j+1].style.color=color;
    ctx.strokeStyle=color;ctx.lineWidth=2;ctx.setLineDash([[],[6,3],[2,3]][j]);
    ctx.beginPath();
    path.forEach((x,i)=>ctx.lineTo(68+(w-70)*i/(path.length-1),12+(h-24)*(hi-x)/(hi-lo)));
    ctx.stroke();
  });
}
window.addEventListener("resize",chart);
matchMedia("(prefers-color-scheme: dark)").addEventListener("change",chart);
function row(table,title,values){
  const tr=document.createElement("tr");
  [title,...values].forEach((v,i)=>{
    const cell=document.createElement(i?"td":"th");
    cell.textContent=v;tr.append(cell);
  });
  $(table).append(tr);
}
function display(data){
  const accounts=["ranked","matched_equal","matched_spy"].map(k=>data.accounts[k]);
  const first=accounts[0];
  const {scope,...settings}=data.settings;
  for(const [k,v] of Object.entries(settings)) study.elements.namedItem(k).value=v;
  for(const box of document.querySelectorAll(".choices input"))box.checked=!scope||scope.symbols.includes(box.value);
  for(const id of ["start","end"]){
    const input=$("#"+id);
    input.value=scope?scope[id]:input.defaultValue;
  }
  key.value=data.receipt;
  const basket=[...document.querySelectorAll(".choices input:checked")].map(box=>box.value);
  $("#dates").textContent=basket.join(", ")+" · First execution session "+first.first_purchase_session+
    " · Liquidation "+first.last_session;
  $("#metrics").replaceChildren();
  for(const [title,k,format] of [["Final value","ending_nav",usd],["Settled cash","ending_cash",usd],
    ["Return","net_return",pct],["Drawdown","drawdown",pct],["Fees","fees",usd]]){
    row("#metrics",title,accounts.map(a=>format(a[k])));
  }
  if(data.pending)row("#metrics","Awaiting payment",["ranked","matched_equal","matched_spy"].map(k=>usd(data.pending[k])));
  $("#trades").replaceChildren();
  data.changes.forEach((f,i)=>row("#trades",f.decision,[f.execution,
    i===data.changes.length-1?"Liquidate":f.target.join(", ")||"Cash",usd(f.fee)]));
  series=accounts.map(a=>a.marks.map(Number));
  results.hidden=false;chart();
}
async function requestStudy(payload){
  const response=await fetch("/api/stock-study",{method:"POST",headers:{"Content-Type":"application/json",
    "X-QuantLab-Token":$('meta[name="quantlab-token"]').content},body:JSON.stringify(payload)});
  const data=await response.json();
  if(!response.ok)throw new Error(data.error||"Archive check failed.");
  return data;
}
const preview=$("#preview"),capacity=$("#capacity"),roster=$("#roster");
function invalidate(){
  capacity.textContent="";
  roster.hidden=true;
}
function settingsForStudy(){
  return Object.fromEntries([...new FormData(study)].map(([k,v])=>[k,Number(v)]));
}
preview.onclick=async()=>{
  invalidate();
  if(!study.reportValidity())return;
  const settings=settingsForStudy();
  preview.disabled=true;
  for(const b of document.querySelectorAll('form button'))b.disabled=true;
  capacity.textContent="Checking the private sample…";
  try{
    const data=await requestStudy({action:"preview",settings});
    if(capacity.textContent==="")return;
    capacity.textContent=`${data.fewest}–${data.most} of 100 stocks passed across ${data.decisions} decisions from ${data.first} to ${data.last}. ${data.shortfalls} dates had fewer than ${settings.top} stocks. The archive labels ${data.counts.selected_delisted} of the 100 as delisted.`;
    if(data.shortfalls)capacity.textContent+=" First shortfall on "+data.shortfall_dates[0]+".";
    $("#symbols").textContent=data.last_pass.join(", ")||"None";
    roster.hidden=false;
  }catch(e){if(capacity.textContent)capacity.textContent=e.message;}
  finally{preview.disabled=false;for(const b of document.querySelectorAll('form button'))b.disabled=false;}
};
async function perform(payload){
  invalidate();
  results.hidden=true;
  const fields=document.querySelectorAll("fieldset");
  preview.disabled=true;
  fields.forEach(f=>f.disabled=true);
  statusLine.textContent="Checking the pinned archive and replaying the accounts…";
  try{
    const data=await requestStudy(payload);
    display(data);
    statusLine.textContent=payload.action==="run"?"Saved privately. Keep the receipt to replay.":"Original inputs and results reproduced.";
  }catch(e){results.hidden=true;statusLine.textContent=e.message;}
  finally{preview.disabled=false;fields.forEach(f=>f.disabled=false);}
}
study.oninput=()=>{invalidate();results.hidden=true;statusLine.textContent="Run to apply changed settings.";};
key.oninput=()=>{results.hidden=true;statusLine.textContent="Replay to verify this receipt.";};
study.onsubmit=e=>{
  e.preventDefault();
  const settings=settingsForStudy();
  const boxes=[...document.querySelectorAll(".choices input")];
  const symbols=boxes.filter(b=>b.checked).map(b=>b.value);
  const start=$("#start"),end=$("#end");
  if(!symbols.length||settings.top>symbols.length){
    statusLine.textContent="Choose at least as many stocks as the maximum, or lower the maximum.";
    return;
  }
  if(symbols.length!==boxes.length||start.value!==start.defaultValue||end.value!==end.defaultValue){
    settings.scope={symbols,start:start.value,end:end.value};
  }
  perform({action:"run",settings});
};
$("#open").onsubmit=e=>{e.preventDefault();perform({action:"replay",receipt:key.value});};
