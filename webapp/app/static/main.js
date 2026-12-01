const cards = [...document.querySelectorAll("[data-product]")];
const search = document.querySelector("[data-search]");
const gender = document.querySelector("[data-filter-gender]");
const brand = document.querySelector("[data-filter-brand]");

function normalize(value) {
  return value.normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase();
}

function filterProducts() {
  const term = normalize(search.value.trim());
  let matches = 0;
  cards.forEach((card) => {
    const show = (!gender.value || card.dataset.gender === gender.value)
      && (!brand.value || normalize(card.dataset.brand) === normalize(brand.value))
      && term.split(/\s+/).every((word) => normalize(card.dataset.text).includes(word));
    card.hidden = !show;
    if (show) matches += 1;
  });
  document.querySelector("[data-empty]").hidden = matches > 0;
  document.querySelector("[data-results]").textContent = `${matches} ${matches === 1 ? "בושם" : "בשמים"}`;
}

search?.addEventListener("input", filterProducts);
gender?.addEventListener("change", filterProducts);
brand?.addEventListener("change", filterProducts);

const toast = document.querySelector(".toast");
let hideToast;
let adding = false;
document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!form.matches("[data-add]")) return;
  event.preventDefault();
  if (adding) return;
  adding = true;
  const feedback = form.closest("dialog")?.querySelector("[data-detail-feedback]") ?? toast;
  const button = form.querySelector("button");
  button.disabled = true;
  clearTimeout(hideToast);
  try {
    const response = await fetch(form.action, {
      method: "POST",
      headers: { "X-Requested-With": "RoyalScents" },
      body: new FormData(form),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    document.querySelectorAll("[data-count]").forEach((badge) => { badge.textContent = result.count; });
    feedback.textContent = "נוסף לסל הקניות.";
  } catch (error) {
    feedback.textContent = error.message && error.name === "Error" ? error.message : "לא הצלחנו לעדכן את הסל. אפשר לנסות שוב.";
  } finally {
    button.disabled = false;
    adding = false;
    hideToast = window.setTimeout(() => { feedback.textContent = ""; }, 3000);
  }
});

const perfumeDialog = document.querySelector("[data-perfume-dialog]");
if (typeof perfumeDialog?.showModal === "function") {
  const content = perfumeDialog.querySelector("[data-perfume-content]");
  const feedback = perfumeDialog.querySelector("[data-detail-feedback]");
  let pending;
  let trigger;
  perfumeDialog.addEventListener("close", () => trigger?.focus());
  document.addEventListener("click", async (event) => {
    const link = event.target.closest("[data-product-link]");
    if (!link || event.defaultPrevented || event.button !== 0 ||
        event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    pending?.abort();
    pending = new AbortController();
    try {
      const response = await fetch(link.href, { signal: pending.signal });
      if (!response.ok) throw new Error("Product unavailable");
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      const detail = page.querySelector("[data-perfume-detail]");
      if (!detail) throw new Error("Product details unavailable");
      trigger = link;
      content.replaceChildren(detail);
      feedback.textContent = "";
      perfumeDialog.showModal();
    } catch (error) {
      if (error.name !== "AbortError") window.location.assign(link.href);
    }
  });
}

const inventory = document.querySelector("[data-inventory]");
if (inventory) {
  const item = inventory.elements.item;
  const size = inventory.elements.size_ml;
  const sizeField = inventory.querySelector("[data-inventory-size]");
  const updateSize = () => {
    const needsSize = item.selectedOptions[0]?.dataset.sizePending === "1";
    sizeField.hidden = !needsSize;
    size.disabled = !needsSize;
    size.required = needsSize;
  };
  item.addEventListener("change", updateSize);
  window.addEventListener("pageshow", updateSize);
  updateSize();
}

const checkout = document.querySelector("[data-checkout]");
if (checkout) {
  const method = checkout.elements.fulfillment_method;
  const address = checkout.elements.address;
  const addressField = checkout.querySelector("[data-delivery-address]");
  const total = checkout.querySelector("[data-checkout-total]");
  const amount = checkout.querySelector("[data-checkout-amount]");
  const picker = checkout.querySelector("[data-checkout-picker]");

  function updateCheckout() {
    const delivers = method.value === "delivery";
    addressField.hidden = !delivers;
    picker.hidden = !delivers;
    picker.disabled = !delivers;
    address.disabled = !delivers;
    address.required = delivers;
    address.minLength = delivers ? 5 : 0;
    total.hidden = !method.value;
    amount.textContent = method.selectedOptions[0]?.dataset.total ?? "";
  }

  method.addEventListener("change", updateCheckout);
  window.addEventListener("pageshow", updateCheckout);
  updateCheckout();
}

document.querySelectorAll("[data-destination-picker]").forEach((picker) => {
  if (!window.L) return;
  const form = picker.closest("form");
  const lat = form.elements.latitude;
  const lon = form.elements.longitude;
  const controls = picker.querySelector("[data-map-controls]");
  const toggle = picker.querySelector("[data-open-destination]");
  const mapElement = picker.querySelector("[data-destination-map]");
  const center = picker.querySelector("[data-mark-center]");
  const clear = picker.querySelector("[data-clear-destination]");
  const locate = picker.querySelector("[data-use-location]");
  const message = picker.querySelector("[data-destination-message]");
  let map, marker;

  function readPoint() {
    if (!lat.value || !lon.value) return null;
    const point = [Number(lat.value), Number(lon.value)];
    return Math.abs(point[0]) <= 90 && Math.abs(point[1]) <= 180 ? point : null;
  }

  function syncMarker() {
    const point = readPoint();
    if (clear) clear.hidden = !point;
    if (!map) return;
    if (!point) {
      marker?.remove();
      marker = null;
    } else if (marker) {
      marker.setLatLng(point);
    } else {
      const redMarker = L.divIcon({
        className: "map-marker-red",
        html: "<span aria-hidden=\"true\"></span>",
        iconSize: [24, 24], iconAnchor: [12, 12], tooltipAnchor: [0, -14],
      });
      marker = L.marker(point, { title: "נקודת המסירה", icon: redMarker }).addTo(map);
    }
  }

  function savePoint(point) {
    lat.value = point.lat.toFixed(6);
    lon.value = point.lng.toFixed(6);
    syncMarker();
    message.textContent = "נקודת המסירה סומנה.";
  }

  function showMap() {
    mapElement.hidden = false;
    center.hidden = false;
    toggle.setAttribute("aria-expanded", "true");
    toggle.textContent = "סגירת מפה";
    if (!map) {
      const point = readPoint();
      map = L.map(mapElement, { scrollWheelZoom: false }).setView(point ?? [32.69, 34.94], point ? 17 : 13);
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      }).addTo(map);
      map.on("click", ({ latlng }) => savePoint(latlng.wrap()));
    }
    map.invalidateSize();
    syncMarker();
  }

  controls.hidden = false;
  toggle.addEventListener("click", () => {
    if (mapElement.hidden) {
      showMap();
    } else {
      mapElement.hidden = true;
      center.hidden = true;
      toggle.setAttribute("aria-expanded", "false");
      toggle.textContent = "פתיחת מפה";
    }
  });
  center.addEventListener("click", () => savePoint(map.getCenter().wrap()));
  clear?.addEventListener("click", () => {
    lat.value = "";
    lon.value = "";
    syncMarker();
    message.textContent = "הסימון הוסר.";
  });
  lat.addEventListener("change", syncMarker);
  lon.addEventListener("change", syncMarker);
  form.elements.fulfillment_method?.addEventListener("change", () => {
    if (!picker.hidden && !mapElement.hidden) map?.invalidateSize();
  });
  if (locate) {
    locate.hidden = !navigator.geolocation || !window.isSecureContext;
    locate.addEventListener("click", () => {
      locate.disabled = true;
      message.textContent = "מאתרים את המיקום…";
      navigator.geolocation.getCurrentPosition(({ coords }) => {
        locate.disabled = false;
        if (picker.hidden) {
          message.textContent = "";
          return;
        }
        showMap();
        const point = L.latLng(coords.latitude, coords.longitude);
        map.setView(point, 17);
        savePoint(point);
        message.textContent = "המיקום סומן. ודאו שזו הכניסה למשלוח.";
      }, () => {
        locate.disabled = false;
        message.textContent = "לא ניתן לקבל את מיקומכם. אפשר לסמן את הכניסה על המפה.";
      }, { enableHighAccuracy: true, timeout: 10000 });
    });
  }
  syncMarker();
});

const tracker = document.querySelector("[data-tracking]");
if (tracker) {
  const mapElement = document.querySelector("#map");
  const statusMessage = document.querySelector("[data-map-status]");
  const labels = [...tracker.querySelectorAll("[data-step]")];
  let map, layer;
  let fitted = false;
  let hadDestination = false;

  function updateMap(data) {
    if (!data.courier || !window.L) {
      mapElement.hidden = true;
      fitted = false;
      statusMessage.textContent = data.status === "delivered" ? "המשלוח נמסר."
        : data.courier ? "לא ניתן לטעון את המפה כרגע." : "המפה תופיע כשמיקום השליח יהיה זמין.";
      return;
    }
    mapElement.hidden = false;
    statusMessage.textContent = data.route ? "מיקום השליח ומסלול הנסיעה בזמן אמת."
      : data.destination ? "מיקום השליח ויעד המשלוח." : "מיקום השליח בזמן אמת.";
    const L = window.L;
    if (!map) {
      map = L.map(mapElement, { scrollWheelZoom: false });
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      }).addTo(map);
      layer = L.layerGroup().addTo(map);
    }
    map.invalidateSize();
    layer.clearLayers();
    const redMarker = L.divIcon({
      className: "map-marker-red",
      html: "<span aria-hidden=\"true\"></span>",
      iconSize: [24, 24], iconAnchor: [12, 12], tooltipAnchor: [0, -14],
    });
    L.marker(data.courier, { title: "שליח", icon: redMarker }).addTo(layer).bindTooltip("שליח");
    if (data.destination) L.marker(data.destination, { title: "יעד המשלוח", icon: redMarker }).addTo(layer).bindTooltip("יעד");
    if (data.route) L.geoJSON(data.route, { style: { color: "#501e30", weight: 4 } }).addTo(layer);
    if (!fitted || Boolean(data.destination) !== hadDestination) {
      if (data.destination) map.fitBounds([data.courier, data.destination], { padding: [28, 28], maxZoom: 16 });
      else map.setView(data.courier, 15);
      fitted = true;
      hadDestination = Boolean(data.destination);
    } else if (!map.getBounds().contains(data.courier)) {
      map.panTo(data.courier);
    }
  }

  async function refresh() {
    let done = false;
    try {
      const response = await fetch(tracker.dataset.tracking);
      if (!response.ok) throw new Error("Tracking unavailable.");
      const data = await response.json();
      labels.forEach((label) => {
        const current = label.dataset.step === data.status;
        label.classList.toggle("current", current);
        if (current) label.setAttribute("aria-current", "step");
        else label.removeAttribute("aria-current");
      });
      if (mapElement) updateMap(data);
      done = data.status === "delivered";
    } catch {
      if (mapElement) {
        mapElement.hidden = true;
        fitted = false;
        statusMessage.textContent = "המעקב אינו זמין כרגע. ננסה שוב בעוד רגע.";
      }
    }
    if (!done) window.setTimeout(refresh, 15000);
  }
  window.addEventListener("DOMContentLoaded", refresh);
}

const driverShare = document.querySelector("[data-driver-share]");
if (driverShare) {
  const start = driverShare.querySelector("[data-driver-start]");
  const stop = driverShare.querySelector("[data-driver-stop]");
  const status = driverShare.querySelector("[data-driver-feedback]");
  let sharing = false;
  let timer;
  let update;
  let generation = 0;

  const send = (payload) => fetch(driverShare.dataset.driverShare, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": driverShare.dataset.csrf },
    body: JSON.stringify(payload),
  });

  function publish(run) {
    navigator.geolocation.getCurrentPosition(async ({ coords }) => {
      if (!sharing || run !== generation) return;
      try {
        update = send({ latitude: coords.latitude, longitude: coords.longitude });
        const response = await update;
        if (!sharing || run !== generation) return;
        if (response.status === 409) {
          status.textContent = "המיקום טרם משותף. השיתוף יתאפשר כשההזמנה תצא למשלוח והקישור יהיה פעיל.";
        } else {
          status.textContent = response.ok ? "המיקום משותף עם הלקוח." : "לא ניתן לעדכן את המיקום כרגע.";
        }
      } catch {
        if (sharing && run === generation) status.textContent = "אין חיבור לשרת כרגע.";
      }
      if (sharing && run === generation) timer = setTimeout(() => publish(run), 12000);
    }, (error) => {
      if (!sharing || run !== generation) return;
      if (error.code === 1) {
        sharing = false;
        start.disabled = false;
        stop.disabled = true;
        status.textContent = "יש לאפשר גישה למיקום בהגדרות הדפדפן ולהתחיל שוב.";
        return;
      }
      status.textContent = "המיקום אינו זמין כרגע. מתבצע ניסיון נוסף.";
      timer = setTimeout(() => publish(run), 12000);
    }, { enableHighAccuracy: true, maximumAge: 5000, timeout: 10000 });
  }

  start.addEventListener("click", () => {
    if (!navigator.geolocation || !window.isSecureContext) {
      status.textContent = "שיתוף מיקום דורש פתיחה של הקישור בחיבור HTTPS.";
      return;
    }
    sharing = true;
    start.disabled = true;
    stop.disabled = false;
    status.textContent = "ממתין למיקום מהטלפון…";
    publish(++generation);
  });

  stop.addEventListener("click", async () => {
    sharing = false;
    ++generation;
    clearTimeout(timer);
    stop.disabled = true;
    await update?.catch(() => {});
    try {
      await send({ stop: true });
    } catch {
      // The tracking endpoint also expires inactive location reports.
    }
    start.disabled = false;
    status.textContent = "שיתוף המיקום הופסק.";
  });
}
