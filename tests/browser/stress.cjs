"use strict";
const assert = require("node:assert/strict");

async function stress(page, activate, audit, mobile) {
  const loc = selector => page.locator(selector);
  const select = (id, value) => loc("#"+id).selectOption(value);
  const text = id => loc("#"+id).innerText();
  assert.equal(await text("scenario-title"), "Equity crash");
  assert.match(await text("checks"), /456 paths verified across 121,296 closes/);
  await audit(page);
  await select("step","0");
  await select("cost","free");
  await select("control","passive");
  // 80% of -34% plus 20% of +0.1%. No frictions, no rebalance.
  const benchmark = loc("#episodes tbody tr").last();
  assert.equal(await benchmark.locator("td").nth(3).innerText(), "-27.18%");
  assert.match(await text("keys"), /80\/20 SPY\/BIL\s+-27.18%/);
  assert.ok(await loc("#confidence").isHidden());
  assert.ok(await loc("#refits").isHidden());
  assert.equal(await loc("#execution-grid button").count(), 3);
  assert.equal(await loc("#scorecard tbody tr").count(), 4);
  assert.equal(await loc("#scorecard tr.benchmark td").nth(3).innerText(), "-27.18%");
  assert.equal(await loc("#scorecard thead th").count(), 9);
  await activate("#attribution summary");
  const spy = loc("#contributions tbody tr").first().locator("td");
  const final = await loc("#stress-data").evaluate(node=>{
    const phases = JSON.parse(node.textContent).scenarios.equity_crash.phases;
    return 80000*(phases.reduce((v,p)=>v*(1+Number(p.targets.SPY)),1)-1);
  });
  assert.ok(Math.abs(Number((await spy.nth(4).innerText()).replace(/[$,]/g,""))-final)<.005001);
  await select("speed","_fast");
  await loc("#inspect").press("Home");
  await loc("#inspect").press("ArrowRight");
  // Half of each log move on day one. First-day gross multiple is the square root.
  const expected = 100*(.8*Math.sqrt(.66)+.2*Math.sqrt(1.001)-1);
  assert.ok((await text("keys")).includes(expected.toFixed(2)+"%"));
  await select("metric","loss");
  await loc("#inspect").press("End");
  assert.equal(await text("cursor"), "Session 252");
  assert.match(await text("keys"), /0.00%/);
  await activate("#joint_decline");
  assert.match(await text("episodes"), /Open/);
  await activate("#inflation");
  assert.match(await text("study-table"), /Tightening/);
  await select("method","minimum");
  await select("step","21");
  await select("delay","2");
  await select("cost","wide");
  await activate("#charges + details summary");
  assert.match(await text("breakdown"), /IEF 6/);
  assert.equal(await text("stability-title"), "Minimum variance stability");
  await activate("#transactions summary");
  assert.equal(await loc("#fills tbody tr").count(),12);
  assert.equal(await loc("#fills tbody tr").nth(1).locator("td").nth(1).innerText(), "Session 23");
  await activate("#walk");
  assert.ok(await loc("#speed").isHidden());
  assert.ok(await loc("#refits").isVisible());
  assert.equal(await loc("#refit-bands .rail").count(), 4);
  assert.equal(await loc("#execution-grid button").count(), 6);
  assert.equal(await loc("#scorecard thead th").count(), 10);
  await activate('[data-method="parity"]');
  await activate('[data-method="equal"]');
  await activate('[data-setting="free0"]');
  assert.equal(await loc("#cost").inputValue(),"free");
  assert.equal(await loc("#delay").inputValue(),"0");
  assert.equal(await loc("#method").inputValue(),"parity");
  assert.equal(await loc("#control").inputValue(),"equal");
  assert.equal(await loc("#scorecard tr.active td").last().innerText(),
    await loc("#estimates tbody tr").first().locator("td").nth(2).innerText());
  assert.equal(await loc("#scorecard tr.active td").nth(5).innerText(),"$0.00");
  await activate('[data-method="minimum"]');
  await activate('[data-method="passive"]');
  await activate('[data-setting="wide2"]');
  assert.equal(await loc("#fills tbody tr").count(),8);
  const first = loc("#study-table tbody tr").first().locator("td");
  assert.equal(await first.nth(4).innerText(), "2023-04-11");
  assert.equal(await first.nth(5).innerText(), "65");
  assert.equal(await loc("#study-table tbody tr").last().locator("td").nth(5).innerText(), "56");
  assert.ok(await loc("#step").isHidden());
  assert.equal(await loc("#study-table tbody tr").count(), 8);
  assert.equal(await loc("#study-table tbody tr").nth(1).locator("td").nth(3).innerText(), "2023-04-11");
  assert.match(await text("allocation"), /Minimum variance/);
  assert.equal(await loc("#windows button").count(),8);
  assert.match(await text("estimates"), /Minimum variance/);
  await activate("#windows button:nth-child(2)");
  assert.equal(await loc("#window").inputValue(),"1");
  assert.match(await text("basis"),/Period 2/i);
  assert.match(await text("attribution-note"),/2023-04-11/);
  const gap = await loc("#windows button:nth-child(2) b").innerText();
  assert.ok((await text("attribution-note")).includes(gap+" net return gap"));
  assert.equal(await loc("#study-table tbody tr.current").count(),1);
  assert.equal(await loc("#fills tbody tr.current").count(),1);
  assert.match(await text("period-note"),/original cash/);
  assert.equal(await loc("#dependence tbody tr").count(),3);
  assert.match(await text("dependence"),/42 sessions/);
  await select("window","7");
  assert.match(await text("attribution-note"),/2024-12-31/);
  assert.equal(await loc("#windows button").last().getAttribute("aria-pressed"),"true");
  await activate("#confidence summary");
  assert.match(await text("assumptions"), /499 paired daily returns/);
  await select("lookback","126");
  assert.equal(await loc("#grid tbody tr").count(), 9);
  assert.equal(await loc("#grid .current").count(), 0);
  await activate("#sensitivity summary");
  await activate("#checks + details summary");
  await audit(page);
  if (mobile) {
    const viewport = page.viewportSize();
    await page.setViewportSize({...viewport,width:320});
    await page.waitForFunction(() => document.querySelector("#graph svg").viewBox.baseVal.width ===
      document.querySelector("#graph").clientWidth);
    await audit(page);
    await page.setViewportSize(viewport);
  }
  await activate("#equity_crash");
  assert.equal(await loc("#step").inputValue(),"21");
  assert.ok(await loc("#confidence").isHidden());
  assert.match(await text("attribution-note"), /Full path/);
  assert.ok(await loc("#period-note").isHidden());
  assert.ok(await loc("#refits").isHidden());
  assert.equal(await loc("#speed").inputValue(),"_fast");
  await audit(page);
  if (!mobile && await page.evaluate(()=>document.documentElement.classList.contains("dark"))) {
    // Exercise both portfolio slots on every exported path, including the walk view
    // after changing crisis controls. Confirm displayed values against unrounded data.
    const checked = await page.evaluate(()=>{
      const get = id=>document.getElementById(id);
      const {paths,refits} = JSON.parse(get("stress-data").textContent);
      const seen = new Set();
      for (const [key,p] of Object.entries(paths)) {
        const [scenario,step,method,cost,delay] = key.split("/");
        if (method==="equal" || method==="passive") continue;
        const benchmark = method==="parity"?"equal":"passive";
        const control = [scenario,step,benchmark,cost,delay].join("/");
        for (const [id,value] of Object.entries({method,step,cost,delay,control:benchmark,
                                                 speed:scenario.endsWith("_fast")?"_fast":""}))
          get(id).value=value;
        get(scenario.replace("_fast","")).click();
        const rows = get("episodes").querySelectorAll("tbody tr");
        const active = get("scorecard").querySelector("tr.active").cells;
        const score = i=>Number(active[i].textContent.replace(/[$,%]| pp/g,""));
        const delta = (p.wealth.at(-1)-paths[control].wealth.at(-1))/1000;
        const cushion = 100*(p.loss-paths[control].loss);
        if (![score(2)-delta,score(3)-100*p.loss,score(4)-cushion,score(5)-p.paid,
              score(6)+score(7)+score(8)-delta].every((d,i)=>Math.abs(d)<(i===4 ? .015001 : .005001)))
          throw Error("Wrong matched row "+key);
        const gap = get("contributions").querySelector("tbody tr:last-child td:last-child");
        if (Math.abs(Number(gap.textContent.replace(/[$,]/g,"")) -
            (p.wealth.at(-1)-paths[control].wealth.at(-1))) > .005001) throw Error("Wrong attribution "+key);
        if (scenario==="walk") {
          const report = refits[cost+"/"+delay];
          const pair = report.trials[method].benchmarks[benchmark];
          const count = get("refit-counts").querySelector("span:last-child b");
          if (count.textContent!==pair.refit.higher_return_and_smaller_loss+"/"+report.draws)
            throw Error("Wrong paired refit count "+key);
          const medians = [...get("refit-bands").querySelectorAll(".row b")];
          [pair.refit.net_return_gap,pair.frozen.net_return_gap,pair.refit.drawdown_cushion,
           pair.frozen.drawdown_cushion].forEach((q,i)=>{
            const rendered = parseFloat(medians[i].textContent.split(" · ")[1]);
            if (!(Math.abs(rendered-100*q.median)<.005001)) throw Error("Wrong refit median "+key);
          });
          const trial = JSON.parse(get("stress-data").textContent).confidence[[benchmark,cost,delay].join("/")].trials[method];
          const daily = get("estimates").querySelector("tbody tr").cells[1].textContent;
          if (daily!==(1e4*trial.mean_daily_excess).toFixed(2)) throw Error("Wrong estimate "+key);
        }
        for (const [index,record] of [p,paths[control]].entries()) {
          const cells = rows[index].cells;
          const number = i=>Number(cells[i].textContent.replace(/[$,%]/g,""));
          const expected = [record.wealth.at(-1),100*record.loss,record.paid];
          if (![1,3,9].every((i,j)=>Math.abs(number(i)-expected[j])<.005001))
            throw Error("Wrong portfolio for "+key);
          if (scenario==="walk") {
            const rows = get("study-table").querySelectorAll("tbody tr");
            if (record.periods.some((r,i)=>rows[i].cells[9+index].textContent!==(100*r.gain).toFixed(2)+"%"))
              throw Error("Wrong window for "+key);
          }
        }
        seen.add(key);
        seen.add(control);
      }
      return seen.size;
    });
    assert.equal(checked,456);
  }
}

module.exports = {stress};
