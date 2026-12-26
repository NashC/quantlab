const prefix=etf?"quantlab.etf.v1.":"quantlab.saved.v1.";
const savedBox=by("savedRuns"),query=by("findRun");
async function digestRun(run){
 const bytes=new TextEncoder().encode(JSON.stringify(run));
 return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),v=>v.toString(16).padStart(2,"0")).join("");
}
function runLabel(p,f){
 return [data.quarters[p.first].days[0],data.quarters[p.last].days.at(-1),f,p.rule,p.count+" positions",p.policy,p.bp+" bp"].join(" · ");
}
function listRuns(){
 savedBox.replaceChildren();
 try{
  for(const key of Object.keys(localStorage).filter(k=>k.startsWith(prefix)).sort()){
   let saved;
   try{
    saved=JSON.parse(localStorage.getItem(key));
    if(!saved||typeof saved.label!=="string"||saved.label!==runLabel(saved.p,saved.f))throw Error();
   }catch{
    add(savedBox,"p","One damaged entry was skipped. Other runs are still available.","hold");
    continue;
   }
   if(!saved.label.toLowerCase().includes(query.value.toLowerCase()))continue;
   const row=add(savedBox,"p","");
   add(row,"span",saved.label+" ");
   add(row,"button","Replay").onclick=async()=>{
    clear();
    const token=generation;
    try{
     const {rule,first,last,count,policy,bp}=saved.p,f=saved.f;
     const p={rule,first,last,count,policy,bp};
     if(typeof rule!=="string"||typeof f!=="string"||!Object.hasOwn(data.funds,f))throw Error();
     const a=continuousLeg(data,p),b=continuousLeg(data,p,f);
     if(a.reason||b.reason||prefix+await digestRun(payload(p,f,a,b))!==key)throw Error();
     if(token!==generation)return;
     choose(p,f);
     add(root,"p","Saved run verified. Edit the settings to try a copy.","ok");
    }catch{
     if(token===generation)add(root,"p","Saved run differs from this release. Check the original JSON export.","hold");
    }
   };
   add(row,"button","Forget").onclick=()=>{
    if(confirm("Forget this saved run in this browser?")){localStorage.removeItem(key);listRuns()}
   };
  }
 }catch{add(savedBox,"p","Browser library unavailable. Use JSON export and replay.")}
}
query.oninput=listRuns;
listRuns();
function offerSave(p,f,a,b){
 const save=add(root,"button","Save in this browser");
 save.onclick=async()=>{
  try{
   const key=prefix+await digestRun(payload(p,f,a,b));
   const label=runLabel(p,f);
   localStorage.setItem(key,JSON.stringify({label,p,f}));
   listRuns();save.textContent="Saved in this browser";
  }catch{save.textContent="Could not save · export JSON instead"}
 };
}
const exportAll=add(by("savedRuns").parentElement,"button","Export saved comparisons");
const feedback=add(exportAll.parentElement,"p","");
feedback.setAttribute("role","status");
exportAll.onclick=async()=>{
 exportAll.disabled=true;
 try{
  const runs=[];
  let skipped=0;
  for(const key of Object.keys(localStorage).filter(k=>k.startsWith(prefix)).sort()){
   try{
    const saved=JSON.parse(localStorage.getItem(key));
    const {rule,first,last,count,policy,bp}=saved.p,f=saved.f;
    const p={rule,first,last,count,policy,bp};
    if(typeof f!=="string"||!Object.hasOwn(data.funds,f)||saved.label!==runLabel(p,f))throw Error();
    const a=continuousLeg(data,p),b=continuousLeg(data,p,f);
    const run=payload(p,f,a,b);
    if(a.reason||b.reason||prefix+await digestRun(run)!==key)throw Error();
    runs.push(run);
   }catch{skipped++}
  }
  feedback.textContent=runs.length+" verified for export · "+skipped+" skipped";
  if(!runs.length)return;
  const body=JSON.stringify({format:"quantlab.comparisons.v1",runs});
  if(runs.length>100||new Blob([body]).size>32*1024*1024){
   feedback.textContent="Library exceeds the replay limit. Export individual comparisons instead.";return;
  }
  const link=document.createElement("a");
  link.href=URL.createObjectURL(new Blob([body],{type:"application/json"}));
  link.download="verified-comparisons.json";link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
 }catch{feedback.textContent="Could not export this library."}
 finally{exportAll.disabled=false}
};
