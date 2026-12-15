(() => {
  "use strict";

  const config = window.SECRET_SANTA_CONFIG || {};
  const configured =
    typeof config.supabaseUrl === "string" &&
    typeof config.supabaseAnonKey === "string" &&
    !config.supabaseUrl.includes("YOUR-PROJECT") &&
    !config.supabaseAnonKey.startsWith("YOUR-");

  const $ = (id) => document.getElementById(id);

  // ---------------------------------------------------------------- API

  // Calls a Postgres function exposed by supabase/schema.sql. Only messages raised
  // on purpose by those functions (error code P0001) are shown to people.
  async function rpc(name, args) {
    if (!configured) throw new Error("This site isn't connected to a database yet.");
    let response;
    try {
      response = await fetch(`${config.supabaseUrl.replace(/\/+$/, "")}/rest/v1/rpc/${name}`, {
        method: "POST",
        headers: { apikey: config.supabaseAnonKey, "Content-Type": "application/json" },
        body: JSON.stringify(args),
      });
    } catch {
      throw new Error("Couldn't reach the server. Check your connection and try again.");
    }
    let data = null;
    try {
      data = await response.json();
    } catch {
      // empty body (e.g. functions returning void)
    }
    if (!response.ok) {
      if (data && data.code === "P0001" && data.message) throw new Error(data.message);
      throw new Error(`Something went wrong (error ${response.status}). Please try again.`);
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

  function setStatus(element, message, kind) {
    element.textContent = message;
    element.className = kind ? `status ${kind}` : "status";
  }

  // "2026-12-23" -> "Wednesday, 23 December 2026" (built from parts so the
  // browser's timezone can't shift the day).
  function formatDate(isoDate) {
    const [year, month, day] = isoDate.split("-").map(Number);
    return new Date(year, month - 1, day).toLocaleDateString(undefined, {
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric",
    });
  }

  // (20, "EUR") -> "20 EUR", (12.5, "EUR") -> "12.5 EUR". Shown with textContent only.
  function formatBudget(amount, currency) {
    const value = Number(amount).toLocaleString(undefined, { maximumFractionDigits: 2 });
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

  const joinStatus = $("join-status");
  let currentCode = "";
  let currentDeadline = "";

  function hideGroup() {
    $("group-info").hidden = true;
    $("join-form").hidden = true;
    currentCode = "";
    currentDeadline = "";
  }

  async function lookupGroup(rawCode) {
    const code = rawCode.trim().toLowerCase();
    hideGroup();
    if (!code) {
      setStatus(joinStatus, "Enter the group code first.", "error");
      return;
    }
    setStatus(joinStatus, "Looking for your group…");
    try {
      const rows = await rpc("get_group", { p_code: code });
      const group = Array.isArray(rows) ? rows[0] : null;
      if (!group) {
        setStatus(joinStatus, "No group found with that code.", "error");
        return;
      }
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
      $("group-info").hidden = false;

      const open = group.status === "open" && todayUtc() <= group.signup_deadline;
      if (open) {
        currentCode = code;
        currentDeadline = group.signup_deadline;
        $("join-form").hidden = false;
        setStatus(joinStatus, "");
        $("join-username").focus();
      } else {
        setStatus(joinStatus, "Signups for this group have closed.", "error");
      }
    } catch (error) {
      setStatus(joinStatus, error.message, "error");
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
      setStatus(joinStatus, "Joining…");
      let participantId;
      try {
        participantId = await rpc("join_group", {
          p_code: currentCode,
          p_username: username,
          p_email: email,
        });
      } catch (error) {
        setStatus(joinStatus, error.message, "error");
        return;
      }
      setStatus(joinStatus, "Sending your confirmation email…");
      const sent = await sendConfirmationNow(participantId);
      form.reset();
      $("join-form").hidden = true;
      const arrival = sent
        ? `We've sent a confirmation link to ${email}: check your inbox, and your spam folder if it isn't there. `
        : `We're sending a confirmation link to ${email}. It should arrive within about 15 minutes. `;
      setStatus(
        joinStatus,
        `Almost done, ${username}! ${arrival}Open it to be included in the draw. ` +
          `Signups close at the end of ${formatDate(currentDeadline)} (UTC).`,
        "ok",
      );
    });
  });

  // ---------------------------------------------------------------- create

  const createStatus = $("create-status");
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
      setStatus(
        createStatus,
        "Enter both a budget amount and a currency, or leave both empty.",
        "error",
      );
      return;
    }
    return withBusy(button, async () => {
      setStatus(createStatus, "Creating group…");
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
        setStatus(createStatus, "");
      } catch (error) {
        setStatus(createStatus, error.message, "error");
      }
    });
  });

  $("copy-link").addEventListener("click", async () => {
    const input = $("share-link");
    try {
      await navigator.clipboard.writeText(input.value);
      setStatus(createStatus, "Link copied.", "ok");
    } catch {
      input.select();
      setStatus(createStatus, "Press Ctrl+C to copy the link.");
    }
  });

  // ---------------------------------------------------------------- confirm

  const confirmStatus = $("confirm-status");

  function showConfirmStatus(message, kind) {
    confirmStatus.textContent = message;
    confirmStatus.className = kind ? `notice ${kind}` : "notice";
    confirmStatus.hidden = false;
  }

  async function confirmSignup(token) {
    // Drop the token from the address bar and history once it has been read.
    const url = new URL(window.location.href);
    url.searchParams.delete("confirm");
    history.replaceState(null, "", url.toString());

    showConfirmStatus("Confirming your email…");
    try {
      const rows = await rpc("confirm_participant", { p_token: token });
      const group = Array.isArray(rows) ? rows[0] : null;
      if (!group) throw new Error("Something went wrong. Please try again.");
      showConfirmStatus(
        `You're confirmed for "${group.name}". Names are drawn the morning after ` +
          `${formatDate(group.signup_deadline)}, then we'll email you who you're gifting.`,
        "ok",
      );
    } catch (error) {
      showConfirmStatus(error.message, "error");
    }
  }

  // ---------------------------------------------------------------- start

  if (!configured) $("setup-warning").hidden = false;

  const tokenFromUrl = new URLSearchParams(window.location.search).get("confirm");
  if (tokenFromUrl) confirmSignup(tokenFromUrl);

  const codeFromUrl = new URLSearchParams(window.location.search).get("code");
  if (codeFromUrl) {
    $("join-code").value = codeFromUrl;
    lookupGroup(codeFromUrl);
  }
})();
