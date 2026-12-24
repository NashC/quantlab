"use strict";
(() => {
  // Import only the net history. Never infer underlying positions or fills.
  globalThis.alignResearchPath = function(data, candidate) {
    const {days,entry,fee_bp}=data;
    if(!candidate||candidate.fee_bp!==fee_bp)throw Error("Choose a research history with the same fee rate.");
    if(!Number.isInteger(entry)||entry<0||entry>=days.length-1||
       !Number.isFinite(fee_bp)||fee_bp<0||!days.every((d,i)=>!i||d>days[i-1]))
      throw Error("Invalid experiment dates or entry.");
    const start=candidate.days.indexOf(days[entry]);
    if(start<0||days.at(-1)>"2020-12-31"||candidate.days.length!==candidate.wealth.length||
       !days.slice(entry).every((d,i)=>candidate.days[start+i]===d))
      throw Error("The research history must cover every trading session from entry to the last close.");
    const levels=candidate.wealth.slice(start,start+days.length-entry);
    if(!levels.every(x=>Number.isFinite(x)&&x>0))throw Error("Invalid research wealth.");
    // At inception the imported account already reflects the initial fill.
    // For a later purchase model one external subscription at the saved fee.
    const scale=start===0?1:10000/((1+fee_bp/10000)*levels[0]);
    const strategy=Array(entry).fill(10000).concat(levels.map(v=>v*scale));
    return {entry,strategy,ending_wealth:strategy.at(-1),imported:true,rebased:start!==0,
            initial:{},charges:0,turnover:[]};
  };

  globalThis.mountScenarios = function(root) {
    root.innerHTML=`<h3>Compare funded allocations</h3>
      <p>Keep up to six alternatives for this snapshot and experiment. Changing either clears this comparison.</p>
      <div class="row"><button type="button" id="keepScenario">Add current allocation</button>
      <button type="button" id="clearScenarios">Clear comparison</button></div>
      <p role="status" id="scenarioStatus"></p>
      <div class="scroll"><table id="scenarioTable" hidden><thead></thead><tbody></tbody></table></div>`;
    const table=root.querySelector("table"), saved=new Map(), status=root.querySelector("p[role]");
    const keep=root.querySelector("#keepScenario"), clear=root.querySelector("#clearScenarios");
    let current=null;
    function render(){
      keep.disabled=!current;
      clear.disabled=!saved.size;
      table.hidden=!saved.size;
      const head=table.tHead,body=table.tBodies[0];
      head.replaceChildren();body.replaceChildren();
      if(!saved.size)return;
      const items=[...saved.values()];
      const hdr=head.insertRow();
      for(const label of ["Metric","Holdings",...items.map(x=>x.name+" · "+x.weight+"%")]){
        const th=document.createElement("th");th.textContent=label;hdr.append(th);
      }
      const pct=n=>(100*n).toFixed(2)+"%", money=n=>n.toLocaleString("en-US",{style:"currency",currency:"USD"});
      const pp=n=>(100*n).toFixed(2)+" pp";
      const baseline=items[0].baseline;
      for(const [label,k,format] of [["Ending value","end",money],["Change in value","net",money],
          ["CAGR","cagr",pct],["Drawdown","drawdown",n=>pct(-n)],["Drawdown improvement","improvement",pp],
          ["Volatility","volatility",pct],["Strategy risk contribution","strategyRisk",pct],
          ["Holdings risk contribution","holdingsRisk",pct],
          ["Diversification difference","diversification",pp],
          ["Largest ETF at entry","largest",pct],["Turnover","turnover",pct],["Fees","cost",money]]){
        const tr=body.insertRow();
        tr.insertCell().textContent=label;
        for(const a of [baseline,...items.map(x=>x.funded)]){
          const v=k==="diversification"&&a===baseline?0:k==="net"?a.end-baseline.end:k==="improvement"?baseline.drawdown-a.drawdown:a[k];
          tr.insertCell().textContent=v==null?"—":format(v);
        }
      }
      const controls=body.insertRow();controls.insertCell();controls.insertCell();
      for(const item of items){
        const btn=document.createElement("button");btn.type="button";btn.textContent="Remove";
        btn.setAttribute("aria-label","Remove "+item.name+" "+item.weight+"%");
        btn.onclick=()=>{saved.delete(item.key);status.textContent="";render();};
        controls.insertCell().append(btn);
      }
    }
    keep.onclick=()=>{
      if(!current)return;
      if(saved.has(current.key)){status.textContent="Already included.";return;}
      if(saved.size>=6){status.textContent="Remove an allocation before adding another.";return;}
      saved.set(current.key,current);status.textContent=saved.size+" saved in this tab.";render();
    };
    clear.onclick=()=>{saved.clear();status.textContent="";render();};
    render();
    return {
      select(item){current=item&&{...item,key:JSON.stringify([item.name,item.weight])};keep.disabled=!current;},
      reset(){current=null;clear.onclick();}
    };
  };
})();
