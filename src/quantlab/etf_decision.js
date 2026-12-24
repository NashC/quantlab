"use strict";
(()=>{
const criteria=[
 ["Growth","Net CAGR","cagr",1],
 ["Drawdown","Maximum drawdown","drawdown",-1],
 ["Volatility","Annualized volatility","volatility",0],
 ["Turnover","Period turnover incl. entry","turnover",0],
 ["Fees","Period fees per $10,000","cost",0],
 ["Largest","Largest ETF at entry","largest",0],
];
function display(n,unit){
 if(!Number.isFinite(n))return "Unavailable";
 return unit==="$"?"$"+n.toFixed(3):n.toFixed(3)+unit;
}
globalThis.mountDecision=function(root){
 root.innerHTML=`<h3>Allocation criteria</h3>
 <p data-allocation></p>
 <p>Growth change is funded minus original net CAGR. Drawdown improvement is original minus funded loss. Both use percentage points (pp). Negative values mean slower growth or deeper losses. Other limits apply to funded values.</p>
 <div class="scroll"><table>
 <thead><tr><th>Measure</th><th>Original</th><th>Funded</th><th>Test value</th><th>Your limit</th><th>Result</th></tr></thead>
 <tbody id="decisionRows"></tbody></table></div>
 <p>Leave a limit blank to skip it. Limits carry over when you switch allocations in this tab. Checks use unrounded values. These historical comparisons are hypothetical.</p>
 <p id="decisionStatus" role="status"></p>
 <button type="button" id="decisionReset">Clear limits</button>`;
 const rows=criteria.map(([id,label,key,direction])=>{
  const row=root.querySelector("#decisionRows").insertRow();
  const unit=key==="cost"?"$":"%";
  const limit=direction?"Min pp":"Max "+unit;
  row.innerHTML=`<th scope="row">${label}</th><td></td><td></td><td></td>
   <td><label>${limit}<input id="decision${id}" aria-label="${label} ${limit}" type="number" step="any"></label></td><td></td>`;
  const input=row.querySelector("input");
  if(!direction)input.min="0";
  input.addEventListener("input",render);
  return {input,key,direction,unit,cells:row.cells};
 });
 let current=null;
 function render(){
  root.hidden=!current;
  root.querySelector("[data-allocation]").textContent=current?
   current.name+" · "+current.weight+"% initial allocation":"";
  let met=0,miss=0,unknown=0,invalid=0;
  for(const {input,key,direction,unit,cells} of rows){
   const scale=unit==="$"?1:100;
   const value=obj=>Number.isFinite(obj?.[key])?obj[key]*scale:NaN;
   const a=value(current?.baseline),b=value(current?.funded);
   const test=direction?direction*(b-a):b;
   cells[1].textContent=display(a,unit);
   cells[2].textContent=display(b,unit);
   cells[3].textContent=display(test,direction?" pp":unit);
   const threshold=input.valueAsNumber;
   let result="Skipped";
   if(!input.validity.valid){invalid++;result="Invalid limit";}
   else if(input.value!==""){
    if(!Number.isFinite(test)){unknown++;result="Unavailable";}
    else {
     const margin=direction?test-threshold:threshold-test;
     const tolerance=16*Number.EPSILON*Math.max(1,direction?Math.abs(a):0,Math.abs(b));
     if(margin>=-tolerance){met++;result="Met";}
     else {miss++;result="Outside limit";}
    }
   }
   cells[5].textContent=result;
  }
  root.querySelector("#decisionStatus").textContent=!current?"":
   met+miss+unknown+invalid?`${met} met · ${miss} outside limit · ${unknown} unavailable · ${invalid} invalid · ${6-met-miss-unknown-invalid} skipped`:
   "Set your own limits to compare this allocation.";
 }
 root.querySelector("#decisionReset").onclick=()=>{
  for(const {input} of rows)input.value="";
  render();
 };
 render();
 return data=>{current=data;render();};
};
})();
