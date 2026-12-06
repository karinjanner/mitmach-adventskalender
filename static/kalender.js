const calendar = document.querySelector(".doors");
const currentDoor = calendar?.querySelector("[data-today]");
const csrf = document.querySelector('meta[name="advent-csrf"]');
const dialog = document.querySelector("#door-dialog");
const dialogContent = document.querySelector("#dialog-content");
const statsChoice = document.querySelector("#statistics-choice");
const statKey = "advent-statistics";
let statsId = "";
let openedFrom;
let lastCard;
let dialogRequest;
let engagedTimer;

function storageGet(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}

function storageSet(key, value) {
  try { localStorage.setItem(key, value); } catch { /* Optional auf diesem Gerät. */ }
}

function track(event, day = 0) {
  if (!statsId) return;
  const data = new URLSearchParams({ event, day, csrf: csrf.content, consent: "1", browser: statsId });
  navigator.sendBeacon("/kalender-ereignis", data);
}

if (statsChoice && csrf?.dataset.statistics === "1") {
  statsId = storageGet(statKey) || "";
  function updateChoice() {
    statsChoice.textContent = statsId ? "Statistik widerrufen" : "Statistik erlauben";
    statsChoice.setAttribute("aria-pressed", String(Boolean(statsId)));
  }
  updateChoice();
  statsChoice.addEventListener("click", () => {
    statsId = statsId ? "" : crypto.randomUUID().replaceAll("-", "");
    storageSet(statKey, statsId);
    updateChoice();
  });
  const sections = new IntersectionObserver((entries, observer) => {
    for (const entry of entries) {
      if (entry.isIntersecting) {
        track("section_view");
        observer.unobserve(entry.target);
      }
    }
  }, { threshold: 0.4 });
  document.querySelectorAll("[data-section]").forEach(section => sections.observe(section));
}

if (currentDoor) {
  const key = `advent-open:${calendar.dataset.storage}:${currentDoor.dataset.today}`;
  const label = currentDoor.querySelector(".door-label");
  const showImage = () => {
    currentDoor.classList.replace("today", "open");
    currentDoor.classList.add("was-today");
    currentDoor.setAttribute("aria-label", `Türchen ${currentDoor.dataset.today}, Beitrag ansehen`);
    label.textContent = "Beitrag ansehen";
  };
  if (storageGet(key) === "1") showImage();
  currentDoor.addEventListener("click", (event) => {
    if (!currentDoor.classList.contains("today")) return;
    event.preventDefault();
    if (currentDoor.dataset.openDoor) {
      track("today_click", currentDoor.dataset.today);
      track("door_open", currentDoor.dataset.today);
    }
    showImage();
    storageSet(key, "1");
  });
}

function engage(card) {
  clearTimeout(engagedTimer);
  if (!card || document.hidden || card.dataset.engaged) return;
  engagedTimer = setTimeout(() => {
    if (!document.hidden && card.isConnected) {
      track("door_engaged", card.dataset.doorCard);
      card.dataset.engaged = "1";
    }
  }, 10000);
}

const direct = document.querySelector("article[data-door-card]");
if (direct) {
  track("door_view", direct.dataset.doorCard);
  engage(direct);
}
document.addEventListener("visibilitychange", () => engage(lastCard || direct));

async function openDoor(anchor) {
  dialogRequest?.abort();
  dialogRequest = new AbortController();
  const signal = dialogRequest.signal;
  if (!dialog.open) {
    openedFrom = anchor;
    dialog.showModal();
  }
  lastCard = null;
  engage(null);
  dialogContent.textContent = "Türchen wird geladen …";
  try {
    const response = await fetch(anchor.href, { signal });
    if (!response.ok) throw new Error("Türchen nicht erreichbar");
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    const card = page.querySelector("article[data-door-card]");
    if (!card) throw new Error("Türchenkarte fehlt");
    if (signal.aborted) return;
    dialogContent.replaceChildren(card);
    lastCard = card;
    track("door_view", card.dataset.doorCard);
    engage(card);
  } catch (error) {
    if (signal.aborted) return;
    dialogContent.textContent = "Das Türchen ist gerade nicht verfügbar. Öffne es direkt oder versuche es erneut.";
    const directLink = document.createElement("a");
    directLink.href = anchor.href;
    directLink.textContent = "Türchen direkt öffnen";
    dialogContent.append(" ", directLink);
  }
}

if (dialog) {
  document.querySelector("#dialog-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    if (lastCard) track("door_close", lastCard.dataset.doorCard);
    dialogRequest?.abort();
    lastCard = null;
    engage(null);
    openedFrom?.focus();
  });
}

document.addEventListener("click", (event) => {
  const target = event.target.closest("a, button");
  if (!target || event.defaultPrevented) return;
  const eventName = target.dataset.event;
  const cardNumber = target.closest("[data-door-card]")?.dataset.doorCard;
  if (eventName) track(eventName, target.dataset.doorHint || cardNumber || 0);
  if (target.dataset.browse) track("door_browse", target.dataset.browse);
  if (target.dataset.doorHint) {
    showHint(target);
    return;
  }
  if (dialog && (target.dataset.openDoor || target.dataset.browse) && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
    event.preventDefault();
    if (target.dataset.openDoor) track("door_open", target.dataset.openDoor);
    openDoor(target);
  }
});

let hintTimer;
function showHint(door) {
  const notice = document.querySelector("#door-notice");
  if (!notice) return;
  const day = door.dataset.doorHint;
  const messages = {
    future: `Türchen ${day} öffnet am ${day}. Dezember.`,
    expired: `Türchen ${day} ist nicht mehr verfügbar.`,
  };
  notice.textContent = messages[door.dataset.state] || `Hinter Türchen ${day} gibt es noch keinen Beitrag.`;
  notice.hidden = false;
  clearTimeout(hintTimer);
  hintTimer = setTimeout(() => { notice.hidden = true; }, 3200);
}

const tokenInput = document.querySelector('input[name="token"]');
if (tokenInput) {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  if (token) {
    tokenInput.value = token;
    history.replaceState(null, "", location.pathname);
    const label = document.querySelector("#access-account");
    if (label && csrf) {
      const body = new URLSearchParams({ csrf: csrf.content, token });
      fetch("/zugang/vorschau", { method: "POST", body })
        .then(response => response.ok ? response.json() : null)
        .then(account => { label.textContent = account ? `${account.name} · ${account.email}` : "Dieser Link ist nicht mehr verfügbar."; })
        .catch(() => { label.textContent = "Die Zugangsvorschau konnte nicht geladen werden."; });
    }
  }
}

if (location.pathname === "/mitmachen/konto") track("participation_start");
if (location.pathname === "/mitmachen/regeln") track("participation_rules");
if (location.pathname === "/kalender-mails") track("mail_form_open");

if (document.body.dataset.embed) {
  for (const anchor of document.querySelectorAll("header a, footer a")) {
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
  }
}

const removeSubmission = document.querySelector('button[value="delete"]');
if (removeSubmission) {
  removeSubmission.form.addEventListener("submit", (event) => {
    if (!window.confirm("Diesen Beitrag dauerhaft löschen?")) event.preventDefault();
  });
}
