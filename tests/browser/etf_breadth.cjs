"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path"),fs=require("node:fs");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try{
  const p=await browser.newPage({viewport:{width:390,height:844}});
  const requests=[];
  p.on("request",r=>requests.push(r.url()));
  p.setDefaultTimeout(4000);
  await p.setContent("<section></section>");
  await p.addScriptTag({path:path.resolve(__dirname,"../../src/quantlab/etf_breadth.js")});
  await p.evaluate(()=>mountBreadth(document.querySelector("section")));
  assert.match(await p.textContent("#issuerCounts"),/150,387.*148,857/);
  await p.click("details summary");
  await p.selectOption("#aliasFilter","yes",{force:true});
  assert.match(await p.textContent("#issuerCounts"),/3,398/);
  await p.selectOption("#issuerFilter","yes",{force:true});
  assert.match(await p.textContent("#issuerCounts"),/^0 linked/);
  await p.selectOption("#aliasFilter","any",{force:true});
  assert.match(await p.textContent("#issuerCounts"),/^140 linked/);
  const keys="eligible,added,member,fundamental,has_roa,has_efficiency,exact_efficiency,base_efficiency,new_efficiency".split(",");
  const values=[[1,0,1,1,1,1,1,1,0],[1,1,2,2,2,2,1,1,1]];
  const monthly=["signal,fill,population,"+keys.join(",")],coverage=["start,stage,rows,listings,delisted"];
  for(let i=0;i<12;i++)for(const [j,pop] of ["active","delisted"].entries())
   monthly.push([new Date(Date.UTC(2020,i,0)).toISOString().slice(0,10),new Date(Date.UTC(2020,i,1)).toISOString().slice(0,10),pop,...values[j]].join(","));
  keys.forEach((k,i)=>coverage.push([2020,k,12*(values[0][i]+values[1][i]),values[0][i]+values[1][i],values[1][i]].join(",")));
  const load=async(a,b)=>{
   await p.setInputFiles("#breadthFiles",[a,b].map((s,i)=>({name:i+".csv",mimeType:"text/csv",buffer:Buffer.from(s)})));
   await p.waitForSelector("#breadthView");
  };
  await load(monthly.join("\n"),coverage.join("\n"));
  await p.selectOption("#breadthMembership","added");
  await p.selectOption("#breadthEvidence","exact_efficiency");
  assert.deepEqual((await p.locator("#breadthRows tr").first().locator("td").allTextContents()).slice(2),["1","1","2","1"]);
  for(const bad of [monthly.slice(0,-1).join("\n"),monthly.join("\n").replace("2020-12-01","2021-01-01"),monthly.join("\n").replace("active","delisted")]){
   await p.setInputFiles("#breadthFiles",[bad,coverage.join("\n")].map((s,i)=>({name:i+".csv",mimeType:"text/csv",buffer:Buffer.from(s)})));
   await p.waitForFunction(()=>document.querySelector("#breadthStatus").textContent.startsWith("Use matching"));
   assert.equal(await p.locator("#breadthRows tr").count(),0);
  }
  if(process.argv[2]){
   await load(...["COVERAGE","MONTHLY"].map(k=>fs.readFileSync(path.join(process.argv[2],"STOCK_BREADTH_"+k+".csv"),"utf8")));
   assert.equal(await p.locator("#breadthRows tr").count(),120);
   assert.match(await p.innerText("#breadthSummary"),/452 distinct.*11,461 listing-months.*2,545 distinct.*139,001 listing-months/);
   await p.selectOption("#breadthPeriod","2012");
   assert.equal(await p.locator("#breadthRows tr").count(),108);
   console.log(await p.innerText("#breadthSummary"));
  }
  assert.deepEqual(requests,[]);
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
