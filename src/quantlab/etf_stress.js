"use strict";
(() => {
  // Inclusive XNYS session counts, including the starting close.
  const episodes = [
    ["Financial crisis","2007-10-09","2009-03-09",356],
    ["2011 selloff","2011-04-29","2011-10-03",109],
    ["2015–16 selloff","2015-05-21","2016-02-11",184],
    ["Late 2018","2018-09-20","2018-12-24",66],
    ["Spring 2020","2020-02-19","2020-03-23",24],
  ];
  const percent = x => (100*x).toFixed(2)+"%";
  function validDay(day) {
    if(typeof day!=="string" || !/^\d{4}-\d{2}-\d{2}$/.test(day) || day>"2020-12-31")return false;
    const date=new Date(day+"T00:00:00Z");
    return date.getUTCDay()>=1 && date.getUTCDay()<=5 && date.toISOString().startsWith(day);
  }
  function drawdown(path,days,start,end) {
    let peak=start,high=start,trough=start,loss=0;
    for(let i=start+1;i<=end;i++) {
      if(path[i]>=path[peak])peak=i;
      const decline=path[i]/path[peak]-1;
      if(decline<loss) {high=peak;trough=i;loss=decline;}
    }
    if(!loss)return "0.00% · no decline";
    let recovered=trough+1;
    while(recovered<days.length && path[recovered]<path[high])recovered++;
    const recovery=recovered===days.length?"open":days[recovered];
    return percent(loss)+" · "+days[trough]+" → "+recovery;
  }
  globalThis.mountStress = function(root) {
    root.innerHTML=`<h3>Historical stress periods</h3>
      <p id="stressStatus" role="status"></p>
      <div class="scroll"><table id="stressTable" hidden><thead><tr>
        <th>Period</th><th>Original</th><th>Funded</th><th>Funded − original</th>
        <th>Original drawdown · low → recovery</th><th>Funded drawdown · low → recovery</th>
      </tr></thead><tbody></tbody></table></div>`;
    const status=root.querySelector("#stressStatus"),table=root.querySelector("table"),body=table.tBodies[0];
    root.hidden=true;
    return data=>{
      root.hidden=!data;
      table.hidden=true;
      body.replaceChildren();
      status.textContent="";
      if(!data)return;
      const {days,baseline,funded}=data;
      if(![days,baseline,funded].every(Array.isArray) || !days.length ||
          baseline.length!==days.length || funded.length!==days.length ||
          !Array.from(days).every((d,i)=>validDay(d) && (!i || days[i-1]<d) &&
            [baseline[i],funded[i]].every(v=>Number.isFinite(v) && v>0))) {
        status.textContent="Use matching daily net wealth histories through December 2020.";
        return;
      }
      function add(label,start,end) {
        const original=baseline[end]/baseline[start]-1, result=funded[end]/funded[start]-1;
        const row=body.insertRow();
        for(const value of [label+" · "+days[start]+" to "+days[end],percent(original),percent(result),
            ((result-original)*100).toFixed(2)+" pp",drawdown(baseline,days,start,end),drawdown(funded,days,start,end)])
          row.insertCell().textContent=value;
      }
      for(const [label,from,to,count] of episodes) {
        const start=days.indexOf(from),end=start+count-1;
        if(start>=0 && days[end]===to)add(label,start,end);
      }
      // Use the original portfolio alone to choose the interval. Keep the first tie.
      if(days.length>63) {
        let worst=63;
        for(let i=64;i<days.length;i++)
          if(baseline[i]/baseline[i-63]<baseline[worst]/baseline[worst-63])worst=i;
        add("Worst original 63 sessions",worst-63,worst);
      }
      table.hidden=!body.rows.length;
      status.textContent=table.hidden?"No complete historical period or 63-session return available.":
        "Net close-to-close returns. Fixed periods require full coverage. The rolling comparison uses the original portfolio’s worst 63-session return in hindsight. Each drawdown starts from a peak inside the period. Recovery is the first close back at that peak after the low. Open means unrecovered through "+days.at(-1)+".";
    };
  };
})();
