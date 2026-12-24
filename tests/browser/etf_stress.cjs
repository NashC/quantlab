"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
  const browser=await chromium.launch({channel:"chrome"});
  try{
    const page=await browser.newPage({viewport:{width:390,height:844}});
    const requests=[];
    page.on("request",r=>requests.push(r.url()));
    await page.setContent("<section></section>");
    await page.addScriptTag({path:"src/quantlab/etf_stress.js"});
    await page.evaluate(()=>{window.update=mountStress(document.querySelector("section"));});
    const rows=async data=>{
      await page.evaluate(data=>window.update(data),data);
      return page.locator("#stressTable tbody tr").evaluateAll(rs=>rs.map(r=>Array.from(r.cells,c=>c.textContent)));
    };
    const days=[];
    for(let d=new Date("2020-02-19");days.length<65;d.setUTCDate(d.getUTCDate()+1)){
      const day=d.toISOString().slice(0,10);
      if(d.getUTCDay()%6 && day!=="2020-04-10")days.push(day);
    }
    const baseline=days.map(()=>100), funded=days.map(()=>200);
    baseline[1]=120; baseline[2]=60; baseline[23]=90; baseline[24]=120;
    baseline[63]=80;baseline[64]=60;
    funded[23]=150;funded[63]=125;funded[64]=175;
    const data={days,baseline,funded};
    const [spring,rolling]=await rows(data);
    assert.deepEqual(spring,["Spring 2020 · 2020-02-19 to 2020-03-23","-10.00%","-25.00%","-15.00 pp",
      "-50.00% · 2020-02-21 → 2020-03-24","-25.00% · 2020-03-23 → 2020-03-24"]);
    assert.deepEqual(rolling.slice(1,4),["-50.00%","-12.50%","37.50 pp"]);
    assert.match(rolling[5],/open$/);
    const less=Object.fromEntries(Object.entries(data).map(([k,a])=>[k,a.filter((_,i)=>i!==10)]));
    assert.equal((await rows(less)).length,0);
    const holiday=days.slice();
    holiday[holiday.indexOf("2020-04-09")]="2020-04-10";
    assert.deepEqual(await rows({...data,days:holiday}),[]);
    for(const invalid of [{...data,days:[...days.slice(0,-1),"2021-01-04"]},
        {...data,baseline:baseline.slice(1)},{...data,funded:[0,...funded.slice(1)]},null])
      assert.deepEqual(await rows(invalid),[]);
    assert.equal(await page.locator("section").isVisible(),false);
    assert.deepEqual(requests,[]);
    console.log("Historical stress comparison passed");
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
