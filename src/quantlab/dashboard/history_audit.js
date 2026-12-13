(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const rows = [...byId("rows").children];
  const theme = byId("theme"), order = byId("order"), filter = byId("filter");
  const details = row => byId(row.hash.slice(1));
  const narrow = matchMedia("(max-width:1020px)");
  let selected = rows.find(row => row.hash === location.hash) || rows.find(row => row.hash === "#SPY");

  function inspect(target) {
    selected = target;
    for (const row of rows) {
      details(row).hidden = row !== selected;
      if (row === selected) row.setAttribute("aria-current", "true");
      else row.removeAttribute("aria-current");
    }
  }

  function refresh() {
    const key = order.value;
    rows.sort((a, b) => {
      const diff = key === "symbol" ? 0 : Number(b.dataset[key]) - Number(a.dataset[key]);
      return (key === "coverage" ? -diff : diff) || a.hash.localeCompare(b.hash);
    });
    let count = 0;
    for (const row of rows) {
      row.hidden = Boolean(filter.value && !row.dataset.group.split(" ").includes(filter.value));
      if (!row.hidden) count++;
    }
    byId("rows").replaceChildren(...rows);
    byId("count").textContent = count + " of " + rows.length;
    byId("empty").hidden = count > 0;
    inspect(selected && !selected.hidden ? selected : rows.find(row => !row.hidden));
  }

  for (const row of rows) {
    row.addEventListener("click", event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      inspect(row);
      if (narrow.matches) {
        details(row).focus({preventScroll:true});
        details(row).scrollIntoView({block:"start"});
      }
    });
    details(row).querySelector(".back").addEventListener("click", event => {
      event.preventDefault();
      row.focus({preventScroll:true});
      row.scrollIntoView({block:"center"});
    });
  }
  theme.addEventListener("click", () => document.documentElement.classList.toggle("dark"));
  order.addEventListener("change", refresh);
  filter.addEventListener("change", refresh);
  theme.hidden = byId("filters").hidden = false;
  document.documentElement.classList.add("enhanced");
  refresh();
})();
