(() => {
  const panel = document.querySelector("[data-analytics-id]");
  const preferences = document.querySelector("[data-analytics-preferences]");
  if (!panel || !preferences) return;

  const measurementId = panel.dataset.analyticsId;
  const consentKey = `biglab.analytics-consent.v1.${measurementId}`;
  const disableKey = `ga-disable-${measurementId}`;
  const cookiePrefix = "biglab";
  const heading = panel.querySelector("#analytics-consent-heading");
  const close = panel.querySelector("[data-analytics-close]");
  const statusMessages = panel.querySelectorAll("[data-analytics-status]");
  let choice = null;
  let editing = false;
  let tagAdded = false;

  function readConsent() {
    try {
      const saved = window.localStorage.getItem(consentKey);
      return saved === "granted" || saved === "denied" ? saved : null;
    } catch {
      return null;
    }
  }

  function showPanel(visible) {
    panel.hidden = !visible;
    close.hidden = !editing;
    preferences.setAttribute("aria-expanded", String(visible));
    for (const message of statusMessages) {
      message.hidden = !editing || message.dataset.analyticsStatus !== choice;
    }
  }

  function dismissPanel() {
    const focusInside = panel.contains(document.activeElement);
    const returnToPreferences = editing;
    editing = false;
    showPanel(false);
    if (returnToPreferences) {
      preferences.focus({ preventScroll: true });
    } else if (focusInside) {
      document.querySelector("main")?.focus({ preventScroll: true });
    }
  }

  function addGoogleTag() {
    tagAdded = true;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function () {
      window.dataLayer.push(arguments);
    };
    window.gtag("consent", "default", {
      ad_personalization: "denied",
      ad_storage: "denied",
      ad_user_data: "denied",
      analytics_storage: "denied",
    });
    window.gtag("consent", "update", { analytics_storage: "granted" });
    window.gtag("js", new Date());
    window.gtag("config", measurementId, {
      allow_ad_personalization_signals: false,
      allow_google_signals: false,
      cookie_domain: "none",
      cookie_prefix: cookiePrefix,
      page_location: panel.dataset.pageUrl,
      page_referrer: document.referrer ? new URL(document.referrer).origin : "",
    });

    const script = document.createElement("script");
    script.async = true;
    script.referrerPolicy = "no-referrer";
    script.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(measurementId)}`;
    document.head.append(script);
  }

  function applyConsent(nextChoice) {
    if (nextChoice === choice) return;

    const previousChoice = choice;
    choice = nextChoice;
    window[disableKey] = choice !== "granted";
    if (choice === "granted" && !tagAdded) {
      addGoogleTag();
    } else if (tagAdded) {
      window.gtag("consent", "update", { analytics_storage: choice || "denied" });
    }

    if (previousChoice === "granted" && choice !== "granted") {
      for (const name of [`${cookiePrefix}_ga`, `${cookiePrefix}_ga_${measurementId.slice(2)}`]) {
        document.cookie = `${name}=; Path=/; Max-Age=0; SameSite=Lax`;
      }
    }
  }

  function syncConsent() {
    applyConsent(readConsent());
    if (!editing && choice !== null) {
      dismissPanel();
    } else {
      showPanel(true);
    }
  }

  preferences.hidden = false;
  preferences.addEventListener("click", () => {
    editing = true;
    showPanel(true);
    heading.focus({ preventScroll: true });
  });
  close.addEventListener("click", dismissPanel);
  panel.addEventListener("keydown", (event) => {
    if (event.key === "Escape") dismissPanel();
  });
  for (const button of panel.querySelectorAll("[data-analytics-choice]")) {
    button.addEventListener("click", () => {
      const selected = button.dataset.analyticsChoice;
      try {
        window.localStorage.setItem(consentKey, selected);
      } catch {
        // The choice can still be applied to this page when storage is disabled.
      }
      applyConsent(selected);
      dismissPanel();
    });
  }
  window.addEventListener("storage", (event) => {
    if (event.key === consentKey || event.key === null) syncConsent();
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) syncConsent();
  });
  syncConsent();
})();
