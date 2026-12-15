(() => {
  "use strict";

  const config = window.SECRET_SANTA_CONFIG || {};
  const configured =
    typeof config.supabaseUrl === "string" &&
    typeof config.supabaseAnonKey === "string" &&
    !config.supabaseUrl.includes("YOUR-PROJECT") &&
    !config.supabaseAnonKey.startsWith("YOUR-");

  const $ = (id) => document.getElementById(id);
  const { t, getLang, locale, onChange } = window.SecretSantaI18n;

  // An error whose text is looked up in the current language when it is shown.
  function appError(key, params, fallbackText) {
    return Object.assign(new Error(fallbackText ?? key), { i18nKey: key, i18nParams: params });
  }

  function errorText(error) {
    return error.i18nKey ? t(error.i18nKey, error.i18nParams) : error.message;
  }

  // Messages raised on purpose by supabase/schema.sql (error code P0001) are English;
  // these are their translations. A message that isn't listed is shown as it came.
  const SERVER_MESSAGES = {
    "Group name must be 1 to 80 characters.": "srv.groupName",
    'Code must be 6 to 40 characters: letters, digits, "-" or "_".': "srv.code",
    "Both dates are required.": "srv.dates",
    "The signup deadline cannot be in the past.": "srv.deadlinePast",
    "The gift date must be on or after the signup deadline.": "srv.giftBeforeDeadline",
    "Enter both a budget amount and a currency, or leave both empty.": "create.budgetBoth",
    "The budget must be greater than 0 and less than 100,000,000.": "srv.budgetRange",
    "The currency must be 10 characters or fewer.": "srv.currency",
    "That code is already taken. Please choose another one.": "srv.codeTaken",
    "No group found with that code.": "lookup.notFound",
    "Signups for this group have closed.": "lookup.closed",
    "Username must be 1 to 40 characters.": "srv.username",
    "Please enter a valid email address.": "srv.email",
    "That username or email has already joined this group. If you haven't confirmed yet, look for the confirmation email.":
      "srv.alreadyJoined",
    "This confirmation link is not valid.": "srv.badToken",
    "Too late: names for this group have already been drawn.": "srv.tooLate",
  };

  // ---------------------------------------------------------------- API

  // Calls a Postgres function exposed by supabase/schema.sql. Only messages raised
  // on purpose by those functions (error code P0001) are shown to people.
  async function rpc(name, args) {
    if (!configured) throw appError("err.notConfigured");
    let response;
    try {
      response = await fetch(`${config.supabaseUrl.replace(/\/+$/, "")}/rest/v1/rpc/${name}`, {
        method: "POST",
        headers: { apikey: config.supabaseAnonKey, "Content-Type": "application/json" },
        body: JSON.stringify(args),
      });
    } catch {
      throw appError("err.network");
    }
    let data = null;
    try {
      data = await response.json();
    } catch {
      // empty body (e.g. functions returning void)
    }
    if (!response.ok) {
      if (data && data.code === "P0001" && data.message) {
        throw appError(SERVER_MESSAGES[data.message], undefined, data.message);
      }
      throw appError("err.generic", { status: response.status });
    }
    return data;
  }

  // Asks the send-confirmation Edge Function to email the confirmation link now.
  // Resolves to true if the email went out. Any failure (function not deployed, SMTP
  // down, slow network) resolves to false: the draw job sends the email a few minutes
  // later anyway, so the signup itself is never affected.
  async function sendConfirmationNow(participantId) {
    if (typeof participantId !== "string") return false;
    try {
      const response = await fetch(
        `${config.supabaseUrl.replace(/\/+$/, "")}/functions/v1/send-confirmation`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ participant_id: participantId }),
          signal: AbortSignal.timeout(15000),
        },
      );
      if (!response.ok) return false;
      const result = await response.json();
      return result.sent === true;
    } catch {
      return false;
    }
  }

  // ---------------------------------------------------------------- helpers

  // A line of text that is shown in an element and redrawn when the language changes.
  // `build` returns the text (it is called again on every redraw); no `build` clears it.
  const statuses = [];

  function makeStatus(element, baseClass, hideWhenEmpty = false) {
    const status = {
      build: null,
      kind: "",
      set(build, kind) {
        status.build = build || null;
        status.kind = kind || "";
        status.render();
      },
      render() {
        element.textContent = status.build ? status.build() : "";
        element.className = status.kind ? `${baseClass} ${status.kind}` : baseClass;
        if (hideWhenEmpty) element.hidden = !status.build;
      },
    };
    statuses.push(status);
    return status;
  }

  // "2026-12-23" -> "Wednesday, 23 December 2026" / "sreda, 23. decembar 2026."
  // (built from parts so the browser's timezone can't shift the day).
  function formatDate(isoDate) {
    const [year, month, day] = isoDate.split("-").map(Number);
    return new Date(year, month - 1, day).toLocaleDateString(locale(), {
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric",
    });
  }

  // (20, "EUR") -> "20 EUR", (12.5, "EUR") -> "12.5 EUR". Shown with textContent only.
  function formatBudget(amount, currency) {
    const value = Number(amount).toLocaleString(locale(), { maximumFractionDigits: 2 });
    return `${value} ${currency}`;
  }

  const todayUtc = () => new Date().toISOString().slice(0, 10);

  function todayLocal() {
    const now = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  }

  async function withBusy(button, task) {
    button.disabled = true;
    try {
      return await task();
    } finally {
      button.disabled = false;
    }
  }

  // ---------------------------------------------------------------- tabs

  const tabs = { join: $("tab-join"), create: $("tab-create") };
  const panels = { join: $("panel-join"), create: $("panel-create") };

  function showTab(name) {
    for (const key of Object.keys(tabs)) {
      const active = key === name;
      tabs[key].setAttribute("aria-selected", String(active));
      tabs[key].tabIndex = active ? 0 : -1;
      panels[key].hidden = !active;
    }
  }

  for (const [name, tab] of Object.entries(tabs)) {
    tab.addEventListener("click", () => showTab(name));
    tab.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        const other = name === "join" ? "create" : "join";
        showTab(other);
        tabs[other].focus();
      }
    });
  }

  // ---------------------------------------------------------------- join

  const joinStatus = makeStatus($("join-status"), "status");
  let currentCode = "";
  let currentDeadline = "";
  let shownGroup = null;

  function hideGroup() {
    $("group-info").hidden = true;
    $("join-form").hidden = true;
    currentCode = "";
    currentDeadline = "";
    shownGroup = null;
  }

  // Fills in the group details. Called again when the language changes, because dates
  // and numbers are written differently.
  function renderGroup() {
    const group = shownGroup;
    if (!group) return;
    $("group-name").textContent = group.name;
    $("group-deadline").textContent = formatDate(group.signup_deadline);
    $("group-gift-date").textContent = formatDate(group.gift_date);
    $("group-count").textContent = String(group.participant_count);
    const hasBudget = group.budget_amount != null && !!group.budget_currency;
    $("group-budget").textContent = hasBudget
      ? formatBudget(group.budget_amount, group.budget_currency)
      : "";
    $("group-budget-label").hidden = !hasBudget;
    $("group-budget").hidden = !hasBudget;
  }

  async function lookupGroup(rawCode) {
    const code = rawCode.trim().toLowerCase();
    hideGroup();
    if (!code) {
      joinStatus.set(() => t("lookup.enterCode"), "error");
      return;
    }
    joinStatus.set(() => t("lookup.searching"));
    try {
      const rows = await rpc("get_group", { p_code: code });
      const group = Array.isArray(rows) ? rows[0] : null;
      if (!group) {
        joinStatus.set(() => t("lookup.notFound"), "error");
        return;
      }
      shownGroup = group;
      renderGroup();
      $("group-info").hidden = false;

      const open = group.status === "open" && todayUtc() <= group.signup_deadline;
      if (open) {
        currentCode = code;
        currentDeadline = group.signup_deadline;
        $("join-form").hidden = false;
        joinStatus.set(null);
        $("join-username").focus();
      } else {
        joinStatus.set(() => t("lookup.closed"), "error");
      }
    } catch (error) {
      joinStatus.set(() => errorText(error), "error");
    }
  }

  $("lookup-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const button = event.submitter || event.target.querySelector("button");
    return withBusy(button, () => lookupGroup($("join-code").value));
  });

  $("join-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const form = event.target;
    if (!form.reportValidity()) return;
    const username = $("join-username").value.trim();
    const email = $("join-email").value.trim();
    const button = event.submitter || form.querySelector("button");
    return withBusy(button, async () => {
      joinStatus.set(() => t("join.joining"));
      let participantId;
      try {
        // The language picked on the site is stored with the signup and used for every
        // email this person gets (confirmation, match, cancellation).
        participantId = await rpc("join_group", {
          p_code: currentCode,
          p_username: username,
          p_email: email,
          p_language: getLang(),
        });
      } catch (error) {
        joinStatus.set(() => errorText(error), "error");
        return;
      }
      joinStatus.set(() => t("join.sending"));
      const sent = await sendConfirmationNow(participantId);
      const deadline = currentDeadline;
      form.reset();
      $("join-form").hidden = true;
      joinStatus.set(
        () =>
          t(sent ? "join.done.sent" : "join.done.queued", {
            name: username,
            email,
            date: formatDate(deadline),
          }),
        "ok",
      );
    });
  });

  // ---------------------------------------------------------------- create

  const createStatus = makeStatus($("create-status"), "status");
  const CODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"; // no look-alike characters

  function generateCode() {
    const bytes = crypto.getRandomValues(new Uint8Array(8));
    return "santa-" + Array.from(bytes, (b) => CODE_ALPHABET[b % CODE_ALPHABET.length]).join("");
  }

  $("generate-code").addEventListener("click", () => {
    $("create-code").value = generateCode();
  });

  $("create-deadline").min = todayLocal();
  $("create-gift-date").min = todayLocal();
  $("create-deadline").addEventListener("change", () => {
    const deadline = $("create-deadline").value;
    if (deadline) $("create-gift-date").min = deadline;
  });

  $("create-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const form = event.target;
    if (!form.reportValidity()) return;
    const button = event.submitter || form.querySelector("button[type=submit]");
    $("create-result").hidden = true;
    const budgetAmount = $("create-budget-amount").value.trim();
    const budgetCurrency = $("create-budget-currency").value.trim();
    if ((budgetAmount === "") !== (budgetCurrency === "")) {
      createStatus.set(() => t("create.budgetBoth"), "error");
      return;
    }
    return withBusy(button, async () => {
      createStatus.set(() => t("create.creating"));
      try {
        const code = await rpc("create_group", {
          p_name: $("create-name").value,
          p_code: $("create-code").value,
          p_signup_deadline: $("create-deadline").value,
          p_gift_date: $("create-gift-date").value,
          p_budget_amount: budgetAmount === "" ? null : Number(budgetAmount),
          p_budget_currency: budgetCurrency === "" ? null : budgetCurrency,
        });
        const link = new URL(window.location.href);
        link.search = "";
        link.hash = "";
        link.searchParams.set("code", code);
        $("share-link").value = link.toString();
        $("result-code").textContent = code;
        $("create-result").hidden = false;
        form.reset();
        createStatus.set(null);
      } catch (error) {
        createStatus.set(() => errorText(error), "error");
      }
    });
  });

  $("copy-link").addEventListener("click", async () => {
    const input = $("share-link");
    try {
      await navigator.clipboard.writeText(input.value);
      createStatus.set(() => t("create.copied"), "ok");
    } catch {
      input.select();
      createStatus.set(() => t("create.copyManual"));
    }
  });

  // ---------------------------------------------------------------- confirm

  const confirmStatus = makeStatus($("confirm-status"), "notice", true);

  async function confirmSignup(token) {
    // Drop the token from the address bar and history once it has been read.
    const url = new URL(window.location.href);
    url.searchParams.delete("confirm");
    history.replaceState(null, "", url.toString());

    confirmStatus.set(() => t("confirm.confirming"));
    try {
      const rows = await rpc("confirm_participant", { p_token: token });
      const group = Array.isArray(rows) ? rows[0] : null;
      if (!group) throw appError("confirm.generic");
      confirmStatus.set(
        () => t("confirm.done", { name: group.name, date: formatDate(group.signup_deadline) }),
        "ok",
      );
    } catch (error) {
      confirmStatus.set(() => errorText(error), "error");
    }
  }

  // ---------------------------------------------------------------- start

  if (!configured) $("setup-warning").hidden = false;

  // Redraw everything this file writes itself when the language is switched.
  onChange(() => {
    for (const status of statuses) status.render();
    renderGroup();
  });

  const tokenFromUrl = new URLSearchParams(window.location.search).get("confirm");
  if (tokenFromUrl) confirmSignup(tokenFromUrl);

  const codeFromUrl = new URLSearchParams(window.location.search).get("code");
  if (codeFromUrl) {
    $("join-code").value = codeFromUrl;
    lookupGroup(codeFromUrl);
  }
})();
