(() => {
  const slider = document.querySelector("input");
  document.getElementById("fills").addEventListener("change", ({target}) => {
    if (!target.value) return;
    slider.value = target.value;
    slider.dispatchEvent(new Event("input"));
    slider.focus({preventScroll:true});
    target.value = "";
  });
  const measure = document.getElementById("measure");
  function showMeasure() {
    for (const body of document.querySelectorAll(".years tbody")) {
      body.hidden = body.id !== measure.value;
    }
  }
  measure.addEventListener("change", showMeasure);
  showMeasure();
})();
