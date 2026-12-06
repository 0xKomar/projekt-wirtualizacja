// Views by the part of the address after "#":
//   #/             map with the sensor list
//   #/sensors/12   details of sensor 12
//   #/events       all events
// No reload, so the back button in the browser works too.
function route() {
  const sensor = location.hash.match(/^#\/sensors\/(\d+)$/);
  const events = location.hash === "#/events";
  // A view page covers the map, so the map cards are hidden.
  document.body.classList.toggle("view-open", Boolean(sensor || events));
  for (const link of document.querySelectorAll(".nav a")) {
    link.classList.toggle("active", link.getAttribute("href") === (events ? "#/events" : "#/"));
  }
  if (sensor) {
    openDetails(Number(sensor[1]));
  } else {
    closeDetails();
  }
  if (events) {
    openEvents();
  } else {
    closeEvents();
  }
}

window.addEventListener("hashchange", route);
route();
