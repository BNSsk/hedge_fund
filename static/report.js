const month = document.querySelector("#month");
const periods = document.querySelector("#periods");
const form = document.querySelector("form");
const monthFormat = new Intl.DateTimeFormat("en-GB", {
  month: "short", year: "numeric", timeZone: "UTC",
});

function showPeriods() {
  periods.hidden = !month.validity.valid;
  if (periods.hidden) return;
  const [year, number] = month.value.split("-").map(Number);
  for (const [id, offset] of [["nav", 2], ["red", 1], ["sub", 0]]) {
    const period = new Date(0);
    period.setUTCFullYear(year, number - 1 - offset, 1);
    document.getElementById(id).textContent = monthFormat.format(period);
  }
}

month.addEventListener("input", showPeriods);
form.addEventListener("submit", () => {
  const action = new URL(form.action);
  action.searchParams.set("month", month.value);
  form.action = action.href;
});
showPeriods();
