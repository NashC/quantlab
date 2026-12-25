"use strict";
const {chromium}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path");
const {audit}=require("./run.cjs");
async function run(b,width){
 const p=await b.newPage({viewport:{width,height:900},isMobile:width<600});
 p.setDefaultTimeout(6000);
 const errors=[];
 p.on("pageerror",e=>errors.push(e.message));
 let saved;
 const catalog={dates:["2021-01-04","2025-12-31"],matrix:"a".repeat(64),window:{start_year:2021,end_year:2025},
  funds:["AAA","QQQ","SPY","TLT"].map(code=>({code,name:"Fund "+code,venue:"NYSE",warnings:[]})),
  publication:{warnings:0,vintage:"2026-12-13"}};
 await p.route("**/*",async r=>{
  const url=new URL(r.request().url()).pathname;
  if(url!=="/api/etf-lab"){
   const file={"/etf_signal_file.js":"etf_signal_file.js","/etf_signal_restore.js":"etf_signal_restore.js","/etf_signal_list.js":"etf_signal_list.js","/etf_signal_chart.js":"etf_signal_chart.js","/etf_signal_momentum.js":"etf_signal_momentum.js","/etf_signal_volatility.js":"etf_signal_volatility.js","/etf_signal_targets.js":"etf_signal_targets.js","/etf_signal_compare.js":"etf_signal_compare.js","/etf_signal_view.js":"etf_signal_view.js","/etf_local_cost.js":"etf_local_cost.js","/etf_local_orders.js":"etf_local_orders.js","/etf_local_coverage.js":"etf_local_coverage.js","/etf_signal_grid.js":"etf_signal_grid.js","/etf_signal_neighbors.js":"etf_signal_neighbors.js","/etf_signal_ranking.js":"etf_signal_ranking.js","/etf_signal_forward.js":"etf_signal_forward.js","/etf_signal_ties.js":"etf_signal_ties.js","/etf_signal_matched.js":"etf_signal_matched.js","/etf_signal_stability.js":"etf_signal_stability.js","/etf_signal_report.js":"etf_signal_report.js","/etf_signal_friction.js":"etf_signal_friction.js","/etf_signal_months.js":"etf_signal_months.js","/etf_signal_direction.js":"etf_signal_direction.js","/etf_signal_fixed.js":"etf_signal_fixed.js","/etf_signal_contributions.js":"etf_signal_contributions.js","/etf_signal_gearing.js":"etf_signal_gearing.js","/etf_signal_sectors.js":"etf_signal_sectors.js","/etf_signal_overlap.js":"etf_signal_overlap.js","/etf_signal_limits.js":"etf_signal_limits.js","/etf_signal_correlation.js":"etf_signal_correlation.js","/etf_signal_exclusions.js":"etf_signal_exclusions.js","/etf_signal_diversify.js":"etf_signal_diversify.js","/etf_signal_sensitivity.js":"etf_signal_sensitivity.js","/etf_signal_sizing.js":"etf_signal_sizing.js","/etf_signal_targeting.js":"etf_signal_targeting.js","/etf_signal_robustness.js":"etf_signal_robustness.js","/etf_signal_controls.js":"etf_signal_controls.js","/etf_signal_reserve.js":"etf_signal_reserve.js","/etf_signal_ratios.js":"etf_signal_ratios.js","/etf_signal_ladder.js":"etf_signal_ladder.js","/etf_signal_passivecontrols.js":"etf_signal_passivecontrols.js","/etf_signal_bridge.js":"etf_signal_bridge.js","/etf_signal_alternatives.js":"etf_signal_alternatives.js","/etf_signal_scorecard.js":"etf_signal_scorecard.js","/etf_signal_mixes.js":"etf_signal_mixes.js","/etf_signal_rolling.js":"etf_signal_rolling.js","/etf_signal_continuous.js":"etf_signal_continuous.js","/etf_signal_allocations.js":"etf_signal_allocations.js","/etf_signal_schedule.js":"etf_signal_schedule.js","/etf_signal_episodes.js":"etf_signal_episodes.js","/etf_signal_scatter.js":"etf_signal_scatter.js","/etf_signal_explorer.js":"etf_signal_explorer.js","/etf_signal_solver.js":"etf_signal_solver.js","/etf_signal_estimate.js":"etf_signal_estimate.js","/etf_signal_optwalk.js":"etf_signal_optwalk.js","/etf_signal_decisions.js":"etf_signal_decisions.js","/etf_signal_weights.js":"etf_signal_weights.js","/etf_signal_batch.js":"etf_signal_batch.js","/etf_signal_studio.js":"etf_signal_studio.js","/etf_signal_universe.js":"etf_signal_universe.js","/etf_signal_bound.js":"etf_signal_bound.js","/etf_signal_library.js":"etf_signal_library.js","/etf_signal_archive.js":"etf_signal_archive.js","/etf_signal_basket.js":"etf_signal_basket.js","/etf_signal_shocks.js":"etf_signal_shocks.js","/etf_signal_recipe.js":"etf_signal_recipe.js","/etf_signal_subset.js":"etf_signal_subset.js","/etf_signal_scope.js":"etf_signal_scope.js","/etf_signal_ready.js":"etf_signal_ready.js","/etf_signal_desk.js":"etf_signal_desk.js","/etf_signal_paired.js":"etf_signal_paired.js","/etf_signal_validation.js":"etf_signal_validation.js","/etf_signal_eras.js":"etf_signal_eras.js","/etf_signal_fees.js":"etf_signal_fees.js","/etf_signal_research.js":"etf_signal_research.js","/etf_signal_reach.js":"etf_signal_reach.js","/etf_signal_weighted.js":"etf_signal_weighted.js","/etf_signal_resilience.js":"etf_signal_resilience.js","/etf_signal_league.js":"etf_signal_league.js","/etf_signal_lab.js":"etf_signal_lab.js","/etf_signal_profile.js":"etf_signal_profile.js","/etf_signal_qualification.js":"etf_signal_qualification.js","/etf_signal_minimum.js":"etf_signal_minimum.js","/etf_signal_memo.js":"etf_signal_memo.js","/etf_signal_multi.js":"etf_signal_multi.js","/etf_signal_span.js":"etf_signal_span.js","/etf_signal_chronology.js":"etf_signal_chronology.js","/etf_signal_overview.js":"etf_signal_overview.js","/etf_signal_carry.js":"etf_signal_carry.js","/etf_signal_breakdown.js":"etf_signal_breakdown.js","/etf_signal_guard.js":"etf_signal_guard.js","/etf_signal_blendfile.js":"etf_signal_blendfile.js","/etf_signal_tune.js":"etf_signal_tune.js","/etf_signal_regime.js":"etf_signal_regime.js","/etf_signal_resample.js":"etf_signal_resample.js","/etf_signal_center.js":"etf_signal_center.js","/etf_signal_longhistory.js":"etf_signal_longhistory.js","/etf_signal_families.js":"etf_signal_families.js","/etf_signal_sweep.js":"etf_signal_sweep.js","/etf_signal_guided.js":"etf_signal_guided.js","/etf_signal_journal.js":"etf_signal_journal.js","/etf_signal_assets.js":"etf_signal_assets.js","/etf_signal_cycles.js":"etf_signal_cycles.js","/etf_signal_quick.js":"etf_signal_quick.js","/etf_signal_datedpeers.js":"etf_signal_datedpeers.js","/etf_signal_rotation.js":"etf_signal_rotation.js","/etf_signal_fundedguide.js":"etf_signal_fundedguide.js","/etf_signal_guidepair.js":"etf_signal_guidepair.js","/etf_signal_fundexposure.js":"etf_signal_fundexposure.js","/etf_signal_fundrecovery.js":"etf_signal_fundrecovery.js","/etf_signal_fundcosts.js":"etf_signal_fundcosts.js","/etf_signal_fundyears.js":"etf_signal_fundyears.js","/etf_signal_fundcustom.js":"etf_signal_fundcustom.js","/etf_signal_fundcontrol.js":"etf_signal_fundcontrol.js","/etf_signal_fundledger.js":"etf_signal_fundledger.js","/etf_signal_fundreport.js":"etf_signal_fundreport.js","/etf_signal_fundimport.js":"etf_signal_fundimport.js","/etf_signal_fundpin.js":"etf_signal_fundpin.js","/etf_signal_fundprofit.js":"etf_signal_fundprofit.js","/etf_signal_fundedge.js":"etf_signal_fundedge.js","/etf_signal_basketkey.js":"etf_signal_basketkey.js","/etf_signal_peerfinder.js":"etf_signal_peerfinder.js","/etf_signal_warmsearch.js":"etf_signal_warmsearch.js","/etf_signal_fundrelative.js":"etf_signal_fundrelative.js","/etf_signal_peermonth.js":"etf_signal_peermonth.js","/etf_signal_basketreview.js":"etf_signal_basketreview.js","/etf_signal_basketshelf.js":"etf_signal_basketshelf.js","/etf_signal_peerchanges.js":"etf_signal_peerchanges.js","/etf_signal_basketwindow.js":"etf_signal_basketwindow.js","/etf_signal_basketgaps.js":"etf_signal_basketgaps.js","/etf_signal_basketcontrols.js":"etf_signal_basketcontrols.js","/etf_signal_guidecadence.js":"etf_signal_guidecadence.js","/etf_signal_windowfinder.js":"etf_signal_windowfinder.js","/etf_signal_shortfall.js":"etf_signal_shortfall.js","/etf_signal_fundrisk.js":"etf_signal_fundrisk.js","/etf_signal_fundset.js":"etf_signal_fundset.js","/etf_signal_groupexport.js":"etf_signal_groupexport.js","/etf_signal_groupreplay.js":"etf_signal_groupreplay.js","/etf_signal_fundrolling.js":"etf_signal_fundrolling.js","/etf_signal_fundlimits.js":"etf_signal_fundlimits.js","/etf_signal_funddaily.js":"etf_signal_funddaily.js","/etf_signal_funddrift.js":"etf_signal_funddrift.js","/etf_signal_fundloss.js":"etf_signal_fundloss.js","/etf_signal_fundintervals.js":"etf_signal_fundintervals.js","/etf_signal_sizegrid.js":"etf_signal_sizegrid.js","/etf_signal_sizecapture.js":"etf_signal_sizecapture.js","/etf_signal_sizestress.js":"etf_signal_sizestress.js","/etf_signal_sizelimits.js":"etf_signal_sizelimits.js","/etf_signal_sizeannual.js":"etf_signal_sizeannual.js","/etf_signal_sizecadence.js":"etf_signal_sizecadence.js","/etf_signal_sizedelay.js":"etf_signal_sizedelay.js","/etf_signal_sizecsv.js":"etf_signal_sizecsv.js","/etf_signal_fixedrule.js":"etf_signal_fixedrule.js","/etf_signal_fundhold.js":"etf_signal_fundhold.js","/etf_signal_fundbreadth.js":"etf_signal_fundbreadth.js","/etf_signal_fundtrades.js":"etf_signal_fundtrades.js","/etf_signal_groupshelf.js":"etf_signal_groupshelf.js","/etf_signal_groupopen.js":"etf_signal_groupopen.js","/etf_signal_grouprank.js":"etf_signal_grouprank.js","/etf_signal_groupcsv.js":"etf_signal_groupcsv.js","/etf_gold.js":"etf_gold.js","/etf_local_view.js":"etf_local_view.js","/etf_menu_benchmarks.js":"etf_menu_benchmarks.js","/etf_menu_fees.js":"etf_menu_fees.js","/etf_menu_valuation.js":"etf_menu_valuation.js","/etf_menu_years.js":"etf_menu_years.js","/etf_menu.js":"etf_menu.js","/etf_stock_shocks.js":"etf_stock_shocks.js","/etf_stock_impacts.js":"etf_stock_impacts.js","/etf_stock_evidence.js":"etf_stock_evidence.js","/etf_stock_election.js":"etf_stock_election.js","/etf_stock_marks.js":"etf_stock_marks.js","/etf_stock_stress.js":"etf_stock_stress.js","/etf_stock_orders.js":"etf_stock_orders.js","/etf_stock_queue.js":"etf_stock_queue.js","/etf_stock_rank.js":"etf_stock_rank.js","/etf_stock_delay.js":"etf_stock_delay.js","/etf_stock_gaps.js":"etf_stock_gaps.js","/etf_stock_events.js":"etf_stock_events.js","/etf_stock.js":"etf_stock.js","/etf_frontier.js":"etf_frontier.js","/etf_passive.js":"etf_passive.js","/etf_risk_split.js":"etf_risk_split.js","/etf_matched.js":"etf_matched.js","/etf_sweep.js":"etf_sweep.js","/etf_consistency.js":"etf_consistency.js","/etf_stress.js":"etf_stress.js","/etf_decision.js":"etf_decision.js","/etf_broker.js":"etf_broker.js","/etf_scenarios.js":"etf_scenarios.js","/etf_histories.js":"etf_histories.js","/etf_tracking.js":"etf_tracking.js","/etf-lab":"etf_lab.html","/etf_lab.js":"etf_lab.js","/etf_holdings.js":"etf_holdings.js","/etf_leaderboard.js":"etf_leaderboard.js","/etf_impact.js":"etf_impact.js","/etf_breadth.js":"etf_breadth.js"}[url];
   return file?r.fulfill({path:path.resolve(__dirname,"../../src/quantlab/"+file)}):r.abort();
  }
  assert.equal(r.request().headers()["x-quantlab-token"],"__SESSION_TOKEN__");
  const req=r.request().postDataJSON();
  if(req.action==="list")return r.fulfill({json:{items:saved?[{...saved.plan,id:saved.id,count:4}]:[]}});
  if(req.action==="qualify")return r.fulfill({json:catalog});
  if(req.action==="frozen")return r.fulfill({json:{...catalog,frozen:true}});
  if(req.action==="run"){
   const a={ending_wealth:11000,cagr:.04,max_drawdown:.1,cost:4,turnover:1};
   saved={id:"f".repeat(64),plan:req.plan,can_run:true,catalog,result:{days:catalog.dates,fills:1,detail_stride:1,
    accounts:{strategy:a,hold:a,reset:a,benchmark:a},wealth:{strategy:[10000,11000],hold:[10000,11000],reset:[10000,11000],benchmark:[10000,11000]},rebalances:[]}};
  }
  return r.fulfill({json:saved});
 });
 await p.goto("http://127.0.0.1:43617/etf-lab");
 await p.click("#check");await p.waitForSelector("#funds input");
 await p.fill("#search","AAA");await p.click("#all");
 await p.selectOption("#ranking","low_volatility");
 await p.selectOption("#allocation","inverse_volatility");
 await p.selectOption("#benchmark","TLT");
 await p.fill("#fee_bp","17");await p.fill("#name","Test basket");
 await p.click("#run");await p.waitForSelector("#results");
 assert.deepEqual(saved.plan.symbols,["AAA","QQQ","SPY","TLT"]);
 assert.equal(saved.plan.settings.fee_bp,17);
 assert.equal(saved.plan.settings.benchmark,"TLT");
 await audit(p);
 await p.fill("#name","Modified");
 assert.ok(await p.isHidden("#results"));
 await p.click("#library button");
 await p.waitForSelector("#results");
 assert.equal(await p.inputValue("#name"),"Test basket");
 await p.fill("#start","2022-01-03");
 assert.ok(await p.isDisabled("#run"));
 await p.click("#frozen");
 await p.getByText(/Verified frozen sample/).waitFor();
 assert.equal(await p.inputValue("#start"),catalog.dates[0]);
 await p.fill("#search","QQQ");
 await p.click("#whole");
 assert.equal(await p.innerText("#count"),"4 selected");
 assert.equal(await p.inputValue("#search"),"");
 await p.click("#run");
 await p.waitForSelector("#results");
 assert.equal(saved.plan.symbols.length,4);
 assert.deepEqual(errors,[]);
 await p.close();
}
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{for(const width of [1360,390,320])await run(b,width);}
 finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
