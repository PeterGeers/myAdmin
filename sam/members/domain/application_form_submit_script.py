"""
The embedded submit script for the published application form.

A STATIC vanilla-JS constant (no bundler) that runs in the static published page. It reads
EVERYTHING it needs from the DOM (``form.dataset.slug`` / ``form.dataset.apiBase``, each field's
``name`` + ``data-format``), so NO config-origin value is ever interpolated into this string —
that is the XSS-safety guarantee for the script: a malicious config value can only ever land in
an HTML-escaped attribute, never inside this JS.

Split out of :mod:`sam.members.domain.application_form_render` (code-quality task 14): a 300-line
JS asset is a different kind of artifact from the HTML renderer that embeds it, and keeping it
here makes the renderer reviewable. The renderer imports it as ``_SUBMIT_SCRIPT``, so its own
module surface does not change.
"""

from __future__ import annotations

__all__ = ["SUBMIT_SCRIPT"]


# ── The embedded submit script (bugfix bugfix-published-form-submit Task 3.2) ─────────────────
#
# Vanilla JS (no bundler) that runs in the static published page. It is a STATIC constant — it
# reads EVERYTHING it needs from the DOM (`form.dataset.slug` / `form.dataset.apiBase`, each
# field's `name` + `data-format`), so NO config-origin value is ever interpolated into this
# string. That is the XSS-safety guarantee for the script: a malicious config value can only ever
# land in an HTML-escaped attribute, never inside this JS.
#
# On submit it: (a) `preventDefault`s so the native POST to /apply NEVER fires; (b) runs the
# client-side `required` + `format` (EMAIL / IBAN) checks, mapping any failure to an inline
# per-field message; (c) serializes the values into the backend JSON shape — values under
# `fields`, plus `locale` (read from a locale selector if present, else the page lang), `consent`
# (read from a consent control if present — the real consent/locale controls are Task 3.3; until
# then the shape is still correct), an optional `session_key`, and the empty `website` honeypot;
# (d) `fetch`es `POST {apiBase}/public/members/{slug}/applications` with
# `Content-Type: application/json`; (e) maps the response — success state, inline per-field 422
# errors (the backend's RFC-9457 `errors:[{field,...,detail}]` array), and a NEUTRAL message on
# the non-probeable 404 / any other state. No internal detail is surfaced to the applicant.
#
# The EMAIL / IBAN checks mirror `sam/members/domain/field_formats.py` semantics: the EMAIL regex
# is the platform `_EMAIL_PATTERN`; IBAN is the ISO 13616 structural envelope + the mod-97 (ISO
# 7064) checksum computed digit-by-digit (a regex cannot verify the checksum). The server 422
# remains authoritative — these are a convenience.
SUBMIT_SCRIPT = """<script>
(function () {
  "use strict";
  var form = document.querySelector("form.application-form");
  if (!form) { return; }
  var status = form.querySelector(".form-status");

  // EMAIL — mirrors field_formats._EMAIL_PATTERN (local@domain.tld, >=1 dot in domain).
  var EMAIL_RE = /^[a-zA-Z0-9._%+\\-]+@[a-zA-Z0-9.\\-]+\\.[a-zA-Z]{2,}$/;
  function checkEmail(value) {
    return EMAIL_RE.test(String(value).trim())
      ? null
      : "Vul een geldig e-mailadres in.";
  }

  // IBAN — mirrors field_formats.check_iban: ISO 13616 structure + mod-97 (ISO 7064) checksum.
  var IBAN_STRUCTURE = /^[A-Z]{2}[0-9]{2}[A-Z0-9]{1,30}$/;
  function ibanMod97(compact) {
    var rearranged = compact.slice(4) + compact.slice(0, 4);
    var remainder = 0;
    for (var i = 0; i < rearranged.length; i++) {
      var ch = rearranged.charAt(i);
      // 'A'-'Z' -> "10".."35"; '0'-'9' -> the digit itself.
      var chunk = /[A-Z]/.test(ch) ? String(ch.charCodeAt(0) - 55) : ch;
      for (var j = 0; j < chunk.length; j++) {
        remainder = (remainder * 10 + (chunk.charCodeAt(j) - 48)) % 97;
      }
    }
    return remainder;
  }
  function checkIban(value) {
    var compact = String(value).replace(/ /g, "").toUpperCase();
    if (!IBAN_STRUCTURE.test(compact) || ibanMod97(compact) !== 1) {
      return "Vul een geldig IBAN in.";
    }
    return null;
  }

  var CHECKERS = { EMAIL: checkEmail, IBAN: checkIban };

  // The synthetic field key the backend uses for the consent reject (code CONSENT_REQUIRED —
  // `_membership_writes_application._CONSENT_FIELD_KEY`). The wire `code` is the shared
  // `errors.validation.required` i18n leaf, so the RELIABLE runtime signal is the field KEY,
  // not the code — a 422 entry whose `field === "consent"` is the consent-required reject and
  // is mapped to a clear message near the consent control (`[data-field="consent"]`).
  var CONSENT_REQUIRED = "consent";

  function controls() {
    // Every named field control inside the form (inputs / selects / textareas), skipping the
    // honeypot and the submit button.
    return Array.prototype.slice
      .call(form.querySelectorAll("[name]"))
      .filter(function (el) { return el.name && el.name !== "website"; });
  }

  function fieldWrap(el) {
    // The per-field wrapper is `.form-field`; the submit-contract controls (consent, locale)
    // sit in a sibling `.form-meta-field` wrapper (the consent control is
    // `<div class="form-meta-field" data-field="consent">`). Resolve either so the inline
    // message lands inside the control's own wrapper, next to what it refers to.
    var wrap = el.closest ? el.closest(".form-field, .form-meta-field") : null;
    return wrap || el.parentNode;
  }

  function wrapForField(name) {
    // Prefer the control carrying this `name`; fall back to the `[data-field="{name}"]` wrapper
    // (the consent control is addressed by its synthetic `data-field="consent"` key). This lets
    // a server 422 for a synthetic key with no live `[name]` control still resolve a wrapper.
    var el = form.querySelector('[name="' + name + '"]');
    if (el) { return fieldWrap(el); }
    return form.querySelector('[data-field="' + name + '"]');
  }

  // Dutch message by error CODE (the server's English text is never shown). `invalidFormat`
  // is shared by EMAIL / IBAN / other formats, so it is disambiguated by the control's
  // `data-format` token.
  var MSG_REQUIRED = "Dit veld is verplicht.";
  var MSG_DEFAULT = "Ongeldige waarde.";
  var MSG_CONSENT = "Je moet akkoord gaan om je aanmelding te versturen.";
  var CODE_MESSAGES = {
    "errors.validation.required": MSG_REQUIRED,
    "errors.validation.mustNotBeBlank": MSG_REQUIRED,
    "errors.validation.mustBeOneOf": "Kies een geldige waarde.",
    "errors.validation.invalidDate": "Vul een geldige datum in."
  };
  var FORMAT_MESSAGES = {
    EMAIL: "Vul een geldig e-mailadres in.",
    IBAN: "Vul een geldig IBAN in."
  };
  function messageFor(code, name) {
    if (code === "errors.validation.invalidFormat") {
      var el = form.querySelector('[name="' + name + '"]');
      var token = el ? el.getAttribute("data-format") : null;
      return (token && FORMAT_MESSAGES[token]) || MSG_DEFAULT;
    }
    return CODE_MESSAGES[code] || MSG_DEFAULT;
  }

  // A control the applicant cannot see/interact with is not validated client-side.
  function isVisible(el) {
    if (el.disabled || el.type === "hidden") { return false; }
    if (el.closest && el.closest("[hidden]")) { return false; }
    return el.offsetParent !== null;
  }

  var firstErrored = null;
  var errorSeq = 0;

  function clearErrors() {
    Array.prototype.slice
      .call(form.querySelectorAll(".field-error"))
      .forEach(function (n) { n.parentNode.removeChild(n); });
    Array.prototype.slice
      .call(form.querySelectorAll(".has-error"))
      .forEach(function (n) { n.classList.remove("has-error"); });
    Array.prototype.slice
      .call(form.querySelectorAll("[aria-invalid]"))
      .forEach(function (n) {
        n.removeAttribute("aria-invalid");
        n.removeAttribute("aria-describedby");
      });
    firstErrored = null;
    errorSeq = 0;
    if (status) { status.textContent = ""; status.className = "form-status"; }
  }

  function focusFirstError() {
    if (!firstErrored) { return; }
    try {
      if (firstErrored.scrollIntoView) { firstErrored.scrollIntoView({ block: "center" }); }
      if (firstErrored.focus) { firstErrored.focus({ preventScroll: true }); }
    } catch (e) { /* old browsers: leave the page where it is */ }
  }

  // Fallback for an error entry with no target element: append to the form-level message area
  // (textContent only) so it is never dropped silently and several entries do not overwrite.
  function statusAppend(message) {
    if (!status) { return; }
    status.textContent = status.textContent ? status.textContent + " " + message : message;
    status.className = "form-status form-status-error";
  }

  function showFieldError(name, message) {
    var wrap = wrapForField(name);
    if (!wrap) { statusAppend(message); return; }
    var msg = document.createElement("div");
    msg.className = "field-error";
    msg.setAttribute("role", "alert");
    // textContent — NEVER innerHTML — so no message can inject markup.
    msg.textContent = message;
    wrap.appendChild(msg);
    // Mark the wrapper and the control (accessible description -> the message element).
    if (wrap.classList) { wrap.classList.add("has-error"); }
    var control = form.querySelector('[name="' + name + '"]') ||
      wrap.querySelector("input, select, textarea");
    if (control) {
      errorSeq += 1;
      msg.id = "field-error-" + errorSeq;
      control.setAttribute("aria-invalid", "true");
      control.setAttribute("aria-describedby", msg.id);
      if (!firstErrored) { firstErrored = control; }
    }
  }

  function neutral(message) {
    if (status) { status.textContent = message; status.className = "form-status form-status-error"; }
  }

  function clientValidate() {
    var errors = {};
    controls().forEach(function (el) {
      if (!isVisible(el)) { return; }
      var value = el.value == null ? "" : String(el.value);
      if (el.hasAttribute("required") && !value.trim()) {
        errors[el.name] = MSG_REQUIRED;
        return;
      }
      if (!value.trim()) { return; }
      var token = el.getAttribute("data-format");
      var checker = token ? CHECKERS[token] : null;
      if (checker) {
        var problem = checker(value);
        if (problem) { errors[el.name] = problem; }
      }
    });
    return errors;
  }

  function collect() {
    var fields = {};
    controls().forEach(function (el) {
      fields[el.name] = el.value == null ? "" : el.value;
    });
    // Locale: read a locale/lang selector if the page rendered one (Task 3.3); else the page lang.
    var localeEl = form.querySelector('[name="locale"], [name="lang"]');
    var locale = localeEl && localeEl.value
      ? localeEl.value
      : (document.documentElement.getAttribute("lang") || "nl");
    // Consent: read a consent control if present (Task 3.3 wires the real one bound to the notice
    // version); until then an empty object keeps the backend JSON shape correct.
    var consentEl = form.querySelector('[name="consent"]');
    var consent = {};
    if (consentEl) {
      consent.accepted = consentEl.type === "checkbox" ? !!consentEl.checked : !!consentEl.value;
      var version = consentEl.getAttribute("data-notice-version");
      if (version) { consent.version = version; }
    }
    // website is the honeypot — always sent empty from a real browser.
    return {
      fields: fields,
      locale: locale,
      consent: consent,
      session_key: form.getAttribute("data-session-key") || undefined,
      website: ""
    };
  }

  function submitUrl() {
    var base = (form.dataset.apiBase || "").replace(/\\/+$/, "");
    // The backend endpoint is the literal template "/public/members/{slug}/applications" with the
    // slug read from the DOM (`form.dataset.slug`) and URL-encoded — no config value is ever
    // interpolated into this string (XSS-safe). The template literal is kept whole so the path
    // contract is self-evident in the artifact.
    var path = "/public/members/{slug}/applications".replace(
      "{slug}", encodeURIComponent(form.dataset.slug || "")
    );
    return base + path;
  }

  form.addEventListener("submit", function (event) {
    // (a) the native POST to the static /apply page must NEVER fire.
    event.preventDefault();
    clearErrors();

    // (b) client-side presence + format checks (convenience; the server 422 stays authoritative).
    var clientErrors = clientValidate();
    var names = Object.keys(clientErrors);
    if (names.length) {
      names.forEach(function (name) { showFieldError(name, clientErrors[name]); });
      neutral("Controleer de gemarkeerde velden.");
      focusFirstError();
      return;
    }

    // (c)/(d) serialize the backend JSON shape and POST it as JSON.
    var payload = collect();
    fetch(submitUrl(), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    })
      .then(function (response) {
        // (e) map the response — success / inline 422 / neutral everything-else.
        if (response.ok) {
          form.reset();
          if (status) {
            status.textContent = "Bedankt, je aanmelding is ontvangen.";
            status.className = "form-status form-status-success";
          }
          return;
        }
        if (response.status === 422) {
          // The 422 body is the shared per-field envelope: `{errors:[{field, code, detail}]}`
          // (handler `_field_errors_array`). Map EACH entry inline next to its control by its
          // `field` key; the consent reject arrives on the synthetic `CONSENT_REQUIRED` field
          // key (`consent`) and lands near the consent control (`[data-field="consent"]`). The
          // The message is chosen by the entry's CODE (Dutch, via messageFor), never the server
          // text: e.g. errors.validation.required -> "Dit veld is verplicht." (textContent only).
          return response.json().then(function (data) {
            var arr = (data && data.errors) || [];
            if (Array.isArray(arr) && arr.length) {
              var sawConsent = false;
              arr.forEach(function (entry) {
                if (!entry || !entry.field) { return; }
                if (entry.field === CONSENT_REQUIRED) {
                  // Consent-required: a clear, consent-adjacent message near the checkbox.
                  sawConsent = true;
                  showFieldError(CONSENT_REQUIRED, MSG_CONSENT);
                } else {
                  showFieldError(entry.field, messageFor(entry.code, entry.field));
                }
              });
              // APPEND the summary so fallback texts already shown stay visible.
              statusAppend(
                sawConsent
                  ? "Ga akkoord met de voorwaarden en controleer de gemarkeerde velden."
                  : "Controleer de gemarkeerde velden."
              );
              focusFirstError();
            } else {
              // A 422 with no usable per-field array — treat as a neutral validation nudge.
              neutral("Controleer je gegevens en probeer het opnieuw.");
            }
          }).catch(function () {
            neutral("Controleer je gegevens en probeer het opnieuw.");
          });
        }
        // 404 / 5xx / any other opaque state — deliberately non-probeable, no internal detail.
        neutral("Je aanmelding kon niet worden verwerkt. Probeer het later opnieuw.");
      })
      .catch(function () {
        neutral("Je aanmelding kon niet worden verwerkt. Probeer het later opnieuw.");
      });
  });
})();
</script>"""
