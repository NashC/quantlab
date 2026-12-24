const assert=require("node:assert/strict");
const {chromium}=require("playwright");
(async()=>{
  const browser=await chromium.launch({channel:"chrome"});
  try {
    const page=await browser.newPage();
    const requests=[];
    page.on("request",r=>requests.push(r.url()));
    await page.setContent("<section></section>");
    await page.addScriptTag({path:"src/quantlab/etf_broker.js"});
    await page.evaluate(()=>{
      window.results=[];
      mountBroker(document.querySelector("section"),s=>results.push(["holdings",s]),s=>results.push(["account",s]));
    });
    async function upload(text){
      await page.setInputFiles("#brokerFile",{name:"test.csv",mimeType:"text/csv",buffer:Buffer.from(text)});
      await page.waitForSelector("#brokerApply:enabled",{timeout:3000});
    }
    const apply=()=>page.click("#brokerApply");
    const status=()=>page.textContent("#brokerStatus");
    await upload('\uFEFFInstrument,Current Value,Description\r\nspy,"$1,200.50","Fund, ""A"""\r\ncash,USD 20,Cash');
    await page.selectOption("#brokerKey","0");
    await page.fill("#brokerAsOf","2020-02-29");
    await apply();
    await page.selectOption("#brokerMode","account");
    const sample="Run Date,Action,Amount ($)\n2/29/2020,Closing value,110\n2/28/2020,value,100\n2/29/2020,fee,($0.10)\n2/29/2020,fee,-0.20\n2/29/2020,Deposit,10";
    await upload(sample);
    await apply();
    for (const [suffix,expected] of [["Transfer,5",/Unsupported event/],["Value,1",/Duplicate/],["Dividend,-1",/negative/],['buy,"1,2"',/separators/]]) {
      await upload(sample+"\n2/29/2020,"+suffix);
      await apply();
      assert.match(await status(),expected);
    }
    await page.setInputFiles("#brokerFile",{name:"multiple.csv",mimeType:"text/csv",
      buffer:Buffer.from("Account Number,Ticker,Current Value\n123,SPY,100\n456,QQQ,200")});
    await page.waitForFunction(()=>document.querySelector("#brokerStatus").textContent.includes("one account"));
    assert.ok(await page.isDisabled("#brokerApply"));
    await page.click("#brokerClear");
    assert.equal(await page.inputValue("#brokerFile"),"");
    assert.deepEqual(await page.evaluate(()=>results),[
      ["holdings","as_of,symbol,market_value\n2020-02-29,CASH,20\n2020-02-29,SPY,1200.5"],
      ["account","date,type,amount\n2020-02-28,value,100\n2020-02-29,deposit,10\n2020-02-29,fee,0.3\n2020-02-29,value,110"]
    ]);
    assert.deepEqual(requests,[]);
  } finally { await browser.close(); }
})().catch(e=>{ console.error(e); process.exitCode=1; });
