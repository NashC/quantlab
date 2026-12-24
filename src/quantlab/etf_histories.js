"use strict";
(()=>{
  // Worker 3 discovery-v2 exports, through December 2020.
  const pinned={
    "LEADERBOARD.csv": "ff6bb9e8735a21c95a0e85929fed907a9c33129a2814373332a0ffe477f00dc9",
    "classes_paths.csv": "81635e991afa54404469adaf93d313095de908a408b5709ae8ca2092c71061a9",
    "controls_paths.csv": "8971f29ecbe2b3cf15463e2d2218ae31fc5dca476b225d8d1dd1af743e4dd7a7",
    "defense_paths.csv": "765c10c32915fe9f97875a5fcbf3cd95ac52d267a8a03a213a03c1a08de6ed01",
    "growth_paths.csv": "a26c0ad08716927bc906df6da89c1e0fdf2d8dcdb5c667d726183806c6e76777",
    "mixes_paths.csv": "2fab460409fc378ed594082eaa201da4d90a63fc2778bf41a88b7c8d0d101b79",
    "peers_paths.csv": "577bd98001b454237c78dcbd55ff36b8de45623f590168300def4cc33a746cf3",
    "persistence_paths.csv": "01d3657bd8cb10f08d3454824bd382f6e2a7c099603e6833771d00759ab1f0a9",
    "stocks_paths.csv": "18cd032fe7eeac26fcba48045469ae7801d213fdda1fb29999a375e549695c78"
};
  async function checked(file){
    if(!Object.hasOwn(pinned,file.name)||file.size>3000000)throw Error("Select the discovery-v2 leaderboard and its daily path CSVs.");
    const bytes=await file.arrayBuffer();
    const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),
      v=>v.toString(16).padStart(2,"0")).join("");
    if(hash!==pinned[file.name])throw Error("Changed or unrecognized discovery-v2 file: "+file.name);
    const lines=new TextDecoder().decode(bytes).trim().split(/\r?\n/);
    // Exported descriptions can contain quoted commas. Path data is numeric.
    const split=line=>line.split(/,(?=(?:[^"]*"[^"]*")*[^"]*$)/).map(v=>v.replace(/^"|"$/g,"").replaceAll('""','"'));
    return {name:file.name,keys:split(lines.shift()),lines,split};
  }
  function load(files){
    const board=files.find(f=>f.name==="LEADERBOARD.csv");
    if(!board||files.length<2||new Set(files.map(f=>f.name)).size!==files.length)
      throw Error("Choose one LEADERBOARD.csv and at least one distinct daily path file.");
    const paths=new Map(),verified=new Map();
    for(const file of files){
      if(file===board)continue;
      const rows=file.lines.map(line=>line.split(","));
      const days=rows.map(row=>row[0]);
      if(days.some((d,i)=>!/^\d{4}-\d{2}-\d{2}$/.test(d)||d>"2020-12-31"||(i&&d<=days[i-1])))
        throw Error("Expected ordered discovery sessions through 2020.");
      file.keys.forEach((key,i)=>{
        if(!i)return;
        if(paths.has(key))throw Error("Duplicate daily series.");
        paths.set(key,{days,includeEntry:file.name!=="mixes_paths.csv",levels:rows.map(row=>Number(row[i]))});
      });
    }
    let gaps=0,missing=0;
    for(const line of board.lines){
      const fields=board.split(line);
      const r=Object.fromEntries(board.keys.map((k,i)=>[k,fields[i]]));
      if(Number(r.gaps)!==0||Number(r.peer_gaps)!==0){gaps++;continue;}
      if(!paths.has(r.path)){missing++;continue;}
      const {days,levels,includeEntry}=paths.get(r.path);
      const fee=Number(r.fee_bp);
      if(days[0]!==r.start||days.at(-1)!==r.end||!Number.isFinite(fee)||fee!==Number(r.path.split("|")[2]))
        throw Error("Inconsistent dates or costs.");
      const years=(Date.parse(r.end)-Date.parse(r.start))/86400000/365.25;
      let peak=1,loss=0;
      for(const v of levels){
        if(!Number.isFinite(v)||v<=0)throw Error("Expected a positive net history.");
        peak=Math.max(peak,v);
        loss=Math.max(loss,1-v/peak);
      }
      if(!(Math.abs(loss-r.drawdown)<=1e-8&&Math.abs(levels.at(-1)**(1/years)-1-r.cagr)<=1e-8))
        throw Error("Daily returns and leaderboard disagree for "+r.path);
      // Mix exports start their sample at the first close. Others include entry costs.
      let previous=includeEntry?1:null,mean=0,m2=0,n=0;
      for(const v of levels){
        if(previous!==null){
          const daily=v/previous-1,diff=daily-mean;
          mean+=diff/++n;m2+=diff*(daily-mean);
        }
        previous=v;
      }
      if(!(n>1&&Math.abs(Math.sqrt(252*m2/(n-1))-Number(r.volatility))<1e-8))
        throw Error("Reported volatility disagrees with the daily history.");
      if(!verified.has(r.path))verified.set(r.path,{model:r.path,days,includeEntry,wealth:levels.map(v=>10000*v),fee_bp:fee});
    }
    return {verified,gaps,missing};
  }
  globalThis.mountHistories=(root,onChange)=>{
    root.innerHTML=`<h2>Daily research histories</h2>
      <label>Open discovery-v2 files together<input id="historyFiles" type="file" multiple accept=".csv"></label>
      <small>Select LEADERBOARD.csv and one or more *_paths.csv files. Only the reviewed discovery-v2 exports are accepted. Files stay in this tab.</small>
      <p id="historyStatus" role="status"></p>
      <div hidden id="historyView"><label>Research path<select id="historyPath"></select></label>
      <p>Daily paths include costs. Source volatility includes entry except for mixed portfolios. Funded comparisons always measure volatility from the first close.</p></div>
      <button id="historyClear" type="button">Clear histories</button>`;
    const el=id=>root.querySelector("#history"+id);
    const file=el("Files"),choice=el("Path"),status=el("Status"),view=el("View");
    let revision=0;
    function clear(){
      ++revision;file.value="";choice.replaceChildren();choice.onchange=null;
      view.hidden=true;status.textContent="";onChange(null);
    }
    el("Clear").onclick=clear;
    file.onchange=async()=>{
      const files=Array.from(file.files);
      clear();
      const token=revision;
      try{
        if(!files.length||files.length>Object.keys(pinned).length)throw Error("Choose one discovery-v2 set.");
        status.textContent="Checking daily histories…";
        const data=await Promise.all(files.map(checked));
        if(token!==revision)return;
        const {verified,gaps,missing}=load(data);
        choice.add(new Option("Choose a verified path",""));
        for(const key of [...verified.keys()].sort()){
          const path=verified.get(key);
          const [menu,model,fee,scenario]=key.split("|");
          choice.add(new Option(menu+" · "+model+" · "+fee+" bp · "+scenario+" · "+path.days[0]+" – "+path.days.at(-1),key));
        }
        choice.onchange=()=>onChange(verified.get(choice.value)??null);
        status.textContent=verified.size+" distinct paths verified. Skipped "+gaps+" comparison rows with exit gaps and "+missing+" without loaded paths.";
        view.hidden=!verified.size;
      }catch(e){if(token===revision)status.textContent=e.message;}
    };
  };
})();
