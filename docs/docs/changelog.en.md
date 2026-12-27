# Changelog

> Overview of changes per version.

## December 2026

### New

- **Sign in with a passkey** — Signing in now uses a passkey (fingerprint, face or device PIN). Faster and safer than a password, and nothing to remember
- **One-time code by email** — No passkey (yet), or on another device? Choose **"Email me a code"** to request a one-time login code; you can then create a passkey straight away

### Improvements

- **The password is retired** — Password sign-in and "forgot password" are gone. Your account is created by your administrator; you sign in with a passkey or a one-time email code
- **Shorter sessions** — A session expires after 24 hours; you then sign in again with your passkey or an email code
- **Public or shared device** — Tick this when signing in; the tab is logged out automatically when you close it
- **Signing in on another device** — Choose **"Use a phone"** in the prompt to confirm the sign-in with your phone

## April 2026

### New

- **Documentation site** — Full user documentation available at `/docs/` and via in-app help
- **Bilingual** — Documentation available in Dutch and English
- **In-app help** — Help icon on every page opens relevant documentation

### Improvements

- **Email system** — All emails (invitations, password resets, tenant additions) now go through one system (SES) and are tracked in the email log
- **Password reset** — Reset emails now come from `support@jabaki.nl` instead of `no-reply@verificationemail.com`
- **User deletion** — Improved safety: users with access to multiple tenants are no longer accidentally fully deleted
- **Resend invitation** — If the email cannot be sent, the temporary password is displayed for manual sharing
- Initial release of user documentation

---

_Previous changes will be added here with future releases._
