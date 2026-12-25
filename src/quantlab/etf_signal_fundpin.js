"use strict";
globalThis.mountFundPin=function(box,state,current,share,account,add,table,pct,cash){
 const here={...current,share,account};
 function draw(){
  box.replaceChildren();
  const toggle=add("button",state.pin?"Clear pinned allocation":"Pin allocation",box);
  toggle.type="button";toggle.onclick=()=>{state.pin=state.pin?null:here;draw();};
  const pinned=state.pin;
  if(!pinned)return;
  add("p","Pinned for this session · "+pinned.model+" · "+pct(pinned.share)+" · "+pinned.universe+" · "+pinned.fee_bp+" bp.",box);
  if(pinned.check===here.check&&pinned.share===share)return;
  const mismatch=signalGuideDifferences(pinned,here);
  if(mismatch.length){add("p","Allocation comparison withheld. Different "+mismatch.join(", ")+".",box);return;}
  const row=table(["Allocation","Rule","Share","Net CAGR","Drawdown","Volatility","Turnover","Fees per $10k","End per $10k"],box);
  for(const [name,item] of [["Earlier",pinned],["Current",here]])
   row([name,item.model,pct(item.share),pct(item.account.cagr),pct(-item.account.drawdown),pct(item.account.volatility),pct(item.account.turnover),cash(item.account.fees),cash(item.account.nav)]);
  add("p","Change vs pinned allocation · $"+cash(account.nav-pinned.account.nav)+" per $10k · "+((pinned.account.drawdown-account.drawdown)*100).toFixed(2)+" pp reduction in maximum drawdown.",box);
 }
 draw();
};
