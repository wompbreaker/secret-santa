// Serbian (Latin script, the default) and English text for the whole site.
//
// Static text in index.html carries data-i18n="key" (textContent), data-i18n-placeholder,
// data-i18n-title or data-i18n-aria-label. The English text in the HTML is only a
// fallback: applyStatic() replaces it. Text is only ever set with textContent or
// attributes, never as HTML.
//
// The language picked on the site is also sent when someone joins a group (see app.js),
// and decides the language of every email that person gets.
(() => {
  "use strict";

  const STORAGE_KEY = "secret-santa-lang";
  const DEFAULT_LANG = "sr";
  const LOCALES = { sr: "sr-Latn-RS", en: "en-GB" };

  const messages = {
    en: {
      title: "Secret Santa",
      intro:
        "Create a group or join one with its code. When signups close, everyone gets an email telling them who they are buying a gift for.",
      "setup.before": "This site isn't connected to a database yet. Fill in",
      "setup.after": "(see the README).",
      "tabs.label": "What would you like to do?",
      "tab.join": "Join a group",
      "tab.create": "Create a group",
      "join.code": "Group code",
      "join.find": "Find group",
      "group.deadline": "Sign up until",
      "group.giftDate": "Gifts presented on",
      "group.budget": "Suggested budget",
      "group.count": "Confirmed so far",
      "join.name": "Your name",
      "join.email": "Your email",
      "join.hint":
        "We'll email you a link to confirm it, then who you're gifting. Other participants can't see it.",
      "join.submit": "Join group",
      "create.name": "Group name",
      "create.namePlaceholder": "Office Secret Santa 2026",
      "create.code": "Group code",
      "create.codeTitle": "6 to 40 letters, digits, - or _",
      "create.generate": "Generate",
      "create.codeHint":
        '6–40 letters, digits, "-" or "_". Share it only with the people you want to invite.',
      "create.deadline": "Everyone must sign up by",
      "create.deadlineHint":
        "Signup stays open all day (UTC). Names are drawn at 06:00 UTC the morning after.",
      "create.giftDate": "Gifts are presented on",
      "create.budget": "Budget",
      "create.optional": "(optional)",
      "create.currencyLabel": "Budget currency",
      "create.budgetHint":
        "A suggested spend per gift. Fill in both the amount and the currency, or leave both empty.",
      "create.submit": "Create group",
      "result.created": "Group created!",
      "result.send": "Send this link to your colleagues:",
      "result.inviteLabel": "Invite link",
      "result.copy": "Copy",
      "result.orCode": "Or tell them the code:",
      footer:
        "Free and open source. Names are drawn automatically once signups close. Merry Christmas!",

      "lookup.enterCode": "Enter the group code first.",
      "lookup.searching": "Looking for your group…",
      "lookup.notFound": "No group found with that code.",
      "lookup.closed": "Signups for this group have closed.",
      "join.joining": "Joining…",
      "join.sending": "Sending your confirmation email…",
      "join.done.sent":
        "Almost done, {name}! We've sent a confirmation link to {email}: check your inbox, and your spam folder if it isn't there. Open it to be included in the draw. Signups close at the end of {date} (UTC).",
      "join.done.queued":
        "Almost done, {name}! We're sending a confirmation link to {email}. It should arrive within about 15 minutes. Open it to be included in the draw. Signups close at the end of {date} (UTC).",
      "create.budgetBoth":
        "Enter both a budget amount and a currency, or leave both empty.",
      "create.creating": "Creating group…",
      "create.copied": "Link copied.",
      "create.copyManual": "Press Ctrl+C to copy the link.",
      "confirm.confirming": "Confirming your email…",
      "confirm.generic": "Something went wrong. Please try again.",
      "confirm.done":
        'You\'re confirmed for "{name}". Names are drawn the morning after {date}, then we\'ll email you who you\'re gifting.',
      "err.notConfigured": "This site isn't connected to a database yet.",
      "err.network": "Couldn't reach the server. Check your connection and try again.",
      "err.generic": "Something went wrong (error {status}). Please try again.",

      "srv.groupName": "Group name must be 1 to 80 characters.",
      "srv.code": 'Code must be 6 to 40 characters: letters, digits, "-" or "_".',
      "srv.dates": "Both dates are required.",
      "srv.deadlinePast": "The signup deadline cannot be in the past.",
      "srv.giftBeforeDeadline": "The gift date must be on or after the signup deadline.",
      "srv.budgetRange": "The budget must be greater than 0 and less than 100,000,000.",
      "srv.currency": "The currency must be 10 characters or fewer.",
      "srv.codeTaken": "That code is already taken. Please choose another one.",
      "srv.username": "Username must be 1 to 40 characters.",
      "srv.email": "Please enter a valid email address.",
      "srv.alreadyJoined":
        "That username or email has already joined this group. If you haven't confirmed yet, look for the confirmation email.",
      "srv.badToken": "This confirmation link is not valid.",
      "srv.tooLate": "Too late: names for this group have already been drawn.",
    },

    sr: {
      title: "Tajni Deda Mraz",
      intro:
        "Napravite grupu ili se pridružite postojećoj pomoću koda. Kada se prijave zatvore, svako dobija e-poruku o tome kome kupuje poklon.",
      "setup.before": "Sajt još nije povezan sa bazom podataka. Popunite",
      "setup.after": "(pogledajte README).",
      "tabs.label": "Šta želite da uradite?",
      "tab.join": "Pridruži se grupi",
      "tab.create": "Napravi grupu",
      "join.code": "Kod grupe",
      "join.find": "Pronađi grupu",
      "group.deadline": "Prijave do",
      "group.giftDate": "Poklone uručujemo",
      "group.budget": "Predloženi budžet",
      "group.count": "Potvrđeno do sada",
      "join.name": "Vaše ime",
      "join.email": "Vaša e-adresa",
      "join.hint":
        "Poslaćemo vam link za potvrdu, a zatim i ime osobe kojoj kupujete poklon. Ostali učesnici to ne mogu da vide.",
      "join.submit": "Pridruži se grupi",
      "create.name": "Naziv grupe",
      "create.namePlaceholder": "Kancelarijski Tajni Deda Mraz 2026",
      "create.code": "Kod grupe",
      "create.codeTitle": "6 do 40 slova, cifara, - ili _",
      "create.generate": "Generiši",
      "create.codeHint":
        "6–40 slova, cifara, „-“ ili „_“. Podelite ga samo sa ljudima koje želite da pozovete.",
      "create.deadline": "Svi se moraju prijaviti do",
      "create.deadlineHint":
        "Prijave su otvorene ceo dan (UTC). Imena se izvlače u 06:00 UTC narednog jutra.",
      "create.giftDate": "Poklone uručujemo",
      "create.budget": "Budžet",
      "create.optional": "(opciono)",
      "create.currencyLabel": "Valuta budžeta",
      "create.budgetHint":
        "Predloženi iznos po poklonu. Unesite i iznos i valutu, ili ostavite oba polja prazna.",
      "create.submit": "Napravi grupu",
      "result.created": "Grupa je napravljena!",
      "result.send": "Pošaljite ovaj link kolegama:",
      "result.inviteLabel": "Link za pozivnicu",
      "result.copy": "Kopiraj",
      "result.orCode": "Ili im recite kod:",
      footer:
        "Besplatno i otvorenog koda. Imena se izvlače automatski kada se prijave zatvore. Srećni praznici!",

      "lookup.enterCode": "Prvo unesite kod grupe.",
      "lookup.searching": "Tražim vašu grupu…",
      "lookup.notFound": "Nijedna grupa nema taj kod.",
      "lookup.closed": "Prijave za ovu grupu su zatvorene.",
      "join.joining": "Prijavljivanje…",
      "join.sending": "Šaljem e-poruku za potvrdu…",
      "join.done.sent":
        "Skoro gotovo, {name}! Poslali smo link za potvrdu na {email}: proverite prijemno sanduče, a ako ga tamo nema, i spam. Otvorite ga da biste bili uključeni u izvlačenje. Prijave se zatvaraju na kraju dana: {date} (UTC).",
      "join.done.queued":
        "Skoro gotovo, {name}! Šaljemo link za potvrdu na {email}. Trebalo bi da stigne za oko 15 minuta. Otvorite ga da biste bili uključeni u izvlačenje. Prijave se zatvaraju na kraju dana: {date} (UTC).",
      "create.budgetBoth":
        "Unesite i iznos budžeta i valutu, ili ostavite oba polja prazna.",
      "create.creating": "Pravim grupu…",
      "create.copied": "Link je kopiran.",
      "create.copyManual": "Pritisnite Ctrl+C da kopirate link.",
      "confirm.confirming": "Potvrđujem vašu e-adresu…",
      "confirm.generic": "Nešto nije u redu. Pokušajte ponovo.",
      "confirm.done":
        "Potvrđeni ste za grupu „{name}“. Imena se izvlače narednog jutra nakon dana: {date}, a zatim ćemo vam poslati e-poruku o tome kome kupujete poklon.",
      "err.notConfigured": "Sajt još nije povezan sa bazom podataka.",
      "err.network": "Server nije dostupan. Proverite vezu i pokušajte ponovo.",
      "err.generic": "Nešto nije u redu (greška {status}). Pokušajte ponovo.",

      "srv.groupName": "Naziv grupe mora imati od 1 do 80 znakova.",
      "srv.code": "Kod mora imati od 6 do 40 znakova: slova, cifre, „-“ ili „_“.",
      "srv.dates": "Oba datuma su obavezna.",
      "srv.deadlinePast": "Rok za prijavu ne može biti u prošlosti.",
      "srv.giftBeforeDeadline": "Datum uručivanja poklona ne može biti pre roka za prijavu.",
      "srv.budgetRange": "Budžet mora biti veći od 0 i manji od 100.000.000.",
      "srv.currency": "Valuta može imati najviše 10 znakova.",
      "srv.codeTaken": "Taj kod je već zauzet. Izaberite drugi.",
      "srv.username": "Ime mora imati od 1 do 40 znakova.",
      "srv.email": "Unesite ispravnu e-adresu.",
      "srv.alreadyJoined":
        "To ime ili e-adresa su već prijavljeni u ovoj grupi. Ako još niste potvrdili, potražite e-poruku za potvrdu.",
      "srv.badToken": "Ovaj link za potvrdu nije ispravan.",
      "srv.tooLate": "Prekasno: imena za ovu grupu su već izvučena.",
    },
  };

  const listeners = [];
  let lang = DEFAULT_LANG;

  function readStored() {
    try {
      return localStorage.getItem(STORAGE_KEY);
    } catch {
      return null; // storage blocked (private mode, cookies off)
    }
  }

  function writeStored(value) {
    try {
      localStorage.setItem(STORAGE_KEY, value);
    } catch {
      // the choice just won't survive a reload
    }
  }

  // t("join.done.sent", { name }) -> text in the current language. Falls back to English,
  // then to the key itself, so a missing translation is visible but never breaks the page.
  function t(key, params = {}) {
    const text = messages[lang][key] ?? messages.en[key] ?? key;
    return text.replace(/\{(\w+)\}/g, (match, name) =>
      name in params ? String(params[name]) : match,
    );
  }

  function applyStatic() {
    document.documentElement.lang = lang;
    document.title = t("title");
    for (const el of document.querySelectorAll("[data-i18n]")) {
      el.textContent = t(el.dataset.i18n);
    }
    for (const el of document.querySelectorAll("[data-i18n-placeholder]")) {
      el.placeholder = t(el.dataset.i18nPlaceholder);
    }
    for (const el of document.querySelectorAll("[data-i18n-title]")) {
      el.title = t(el.dataset.i18nTitle);
    }
    for (const el of document.querySelectorAll("[data-i18n-aria-label]")) {
      el.setAttribute("aria-label", t(el.dataset.i18nAriaLabel));
    }
    for (const button of document.querySelectorAll(".lang-toggle button[data-lang]")) {
      button.setAttribute("aria-pressed", String(button.dataset.lang === lang));
    }
  }

  function setLang(next) {
    if (!(next in messages) || next === lang) return;
    lang = next;
    writeStored(next);
    applyStatic();
    for (const listener of listeners) listener(lang);
  }

  const stored = readStored();
  if (stored && stored in messages) lang = stored;
  applyStatic();

  for (const button of document.querySelectorAll(".lang-toggle button[data-lang]")) {
    button.addEventListener("click", () => setLang(button.dataset.lang));
  }

  window.SecretSantaI18n = {
    t,
    getLang: () => lang,
    locale: () => LOCALES[lang],
    // Called after the language changed, to redraw text that app.js builds itself.
    onChange: (listener) => listeners.push(listener),
  };
})();
