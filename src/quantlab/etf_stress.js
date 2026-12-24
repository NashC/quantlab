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
  // XNYS weekday closures, exchange_calendars 4.13.4. Limit rolling windows to contiguous sessions.
  const closed=new Set([
    "2007-01-01 2007-01-02 2007-01-15 2007-02-19 2007-04-06 2007-05-28 2007-07-04 2007-09-03 2007-11-22 2007-12-25",
    "2008-01-01 2008-01-21 2008-02-18 2008-03-21 2008-05-26 2008-07-04 2008-09-01 2008-11-27 2008-12-25",
    "2009-01-01 2009-01-19 2009-02-16 2009-04-10 2009-05-25 2009-07-03 2009-09-07 2009-11-26 2009-12-25",
    "2010-01-01 2010-01-18 2010-02-15 2010-04-02 2010-05-31 2010-07-05 2010-09-06 2010-11-25 2010-12-24",
    "2011-01-17 2011-02-21 2011-04-22 2011-05-30 2011-07-04 2011-09-05 2011-11-24 2011-12-26",
    "2012-01-02 2012-01-16 2012-02-20 2012-04-06 2012-05-28 2012-07-04 2012-09-03 2012-10-29 2012-10-30 2012-11-22 2012-12-25",
    "2013-01-01 2013-01-21 2013-02-18 2013-03-29 2013-05-27 2013-07-04 2013-09-02 2013-11-28 2013-12-25",
    "2014-01-01 2014-01-20 2014-02-17 2014-04-18 2014-05-26 2014-07-04 2014-09-01 2014-11-27 2014-12-25",
    "2015-01-01 2015-01-19 2015-02-16 2015-04-03 2015-05-25 2015-07-03 2015-09-07 2015-11-26 2015-12-25",
    "2016-01-01 2016-01-18 2016-02-15 2016-03-25 2016-05-30 2016-07-04 2016-09-05 2016-11-24 2016-12-26",
    "2017-01-02 2017-01-16 2017-02-20 2017-04-14 2017-05-29 2017-07-04 2017-09-04 2017-11-23 2017-12-25",
    "2018-01-01 2018-01-15 2018-02-19 2018-03-30 2018-05-28 2018-07-04 2018-09-03 2018-11-22 2018-12-05 2018-12-25",
    "2019-01-01 2019-01-21 2019-02-18 2019-04-19 2019-05-27 2019-07-04 2019-09-02 2019-11-28 2019-12-25",
    "2020-01-01 2020-01-20 2020-02-17 2020-04-10 2020-05-25 2020-07-03 2020-09-07 2020-11-26 2020-12-25",
  ].join(" ").split(" "));
  function adjacent(a,b){
    const d=new Date(a+"T00:00:00Z");
    do {d.setUTCDate(d.getUTCDate()+1);} while(d.getUTCDay()%6===0 || closed.has(d.toISOString().slice(0,10)));
    return d.toISOString().slice(0,10)===b;
  }
  function validDay(day) {
    if(typeof day!=="string" || !/^\d{4}-\d{2}-\d{2}$/.test(day) || day<"2007-01-01" || day>"2020-12-31" || closed.has(day))return false;
    const date=new Date(day+"T00:00:00Z");
    return date.getUTCDay()>=1 && date.getUTCDay()<=5 && date.toISOString().startsWith(day);
  }
  globalThis.discoverySessions=days=>days.length>1 && days.every((day,i)=>
    validDay(day) && (!i || adjacent(days[i-1],day)));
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
        status.textContent="Use matching XNYS daily net wealth histories from 2007 through December 2020.";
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
      if(days.length>63 && days.every((d,i)=>!i||adjacent(days[i-1],d))) {
        let worst=63;
        for(let i=64;i<days.length;i++)
          if(baseline[i]/baseline[i-63]<baseline[worst]/baseline[worst-63])worst=i;
        add("Worst original 63 sessions",worst-63,worst);
      }
      table.hidden=!body.rows.length;
      status.textContent=table.hidden?"No complete period or contiguous 63-session comparison available. Check for missing sessions.":
        "Net close-to-close returns. Fixed periods require full coverage. The rolling comparison uses the original portfolio’s worst 63-session return in hindsight. Each drawdown starts from a peak inside the period. Recovery is the first close back at that peak after the low. Open means unrecovered through "+days.at(-1)+".";
    };
  };
})();
