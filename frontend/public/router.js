// Views by the part of the address after "#":
//   #/             map with the sensor list
//   #/sensors/12   details of sensor 12
// No reload, so the back button in the browser works too.
function route() {
  const match = location.hash.match(/^#\/sensors\/(\d+)$/);
  if (match) {
    document.body.classList.add("details-open");
    openDetails(Number(match[1]));
  } else {
    document.body.classList.remove("details-open");
    closeDetails();
  }
}

window.addEventListener("hashchange", route);
route();
