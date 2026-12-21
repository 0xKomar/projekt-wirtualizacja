// Views by the part of the address after "#":
//   #/             map with the sensor list
//   #/sensors/12   details of sensor 12
//   #/events       all events
//   #/admin        locations, sensors and alert rules
// No reload, so the back button in the browser works too.
function route() {
  const sensor = location.hash.match(/^#\/sensors\/(\d+)$/);
  const events = location.hash === "#/events";
  const admin = location.hash === "#/admin";
  // A view page covers the map, so the map cards are hidden.
  document.body.classList.toggle("view-open", Boolean(sensor || events || admin));
  const active = events || admin ? location.hash : "#/";
  for (const link of document.querySelectorAll(".nav a")) {
    link.classList.toggle("tab-active", link.getAttribute("href") === active);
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
  if (admin) {
    openAdmin();
  } else {
    closeAdmin();
  }
}

window.addEventListener("hashchange", route);
route();
