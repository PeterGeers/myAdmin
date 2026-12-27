# First Login

> Logging into myAdmin and finding your way around.

## Overview

myAdmin uses AWS Cognito for authentication. Your account is created by your administrator. You sign in with a **passkey** (fingerprint, face or device PIN) or a **one-time code by email** — there is no password.

## What You'll Need

- A modern web browser (Chrome, Firefox, Edge, or Safari)
- The email address your account was created with
- (Recommended) a device that supports passkeys: fingerprint, face or device PIN

## Step by Step

### 1. Open myAdmin

Go to the URL provided by your administrator. You'll see the login screen with an **email field** and the **"Sign in with Passkey"** button.

### 2. Sign in

Enter your **email address** and choose how to sign in.

**With a passkey (recommended)**

Click **Sign in with Passkey** and confirm with your fingerprint, face or device PIN.

**With a one-time code by email**

No passkey (yet), or on another device? Choose the **"Email me a code"** link below the button. You'll receive a one-time code in your inbox; enter it on the **"Enter your code"** screen.

!!! info
After signing in with a code, myAdmin asks: **"Add a passkey to this device?"** Choose **"Create passkey"** — from then on you sign in with your fingerprint, face or PIN. You can also add one later via **Settings → Passkeys**.

**Public or shared device**

Using a computer you share or that isn't yours? Tick **"Public or shared device"**. The tab is logged out automatically when you close it.

**Signing in on another device**

No passkey on this device? Choose **"Use a phone"** in the prompt and confirm the sign-in with your phone.

### 3. Navigation

After logging in, you'll see the main menu with the following sections:

![Navigation menu](../assets/images/banking/uk-functions.png){ width="700" }

| Menu item          | What it does                                         |
| ------------------ | ---------------------------------------------------- |
| **Banking**        | Import bank statements and manage transactions       |
| **Invoices**       | Upload and process invoices                          |
| **STR**            | Short-term rental bookings and revenue               |
| **STR Pricing**    | Pricing recommendations for rental properties        |
| **Reports**        | Dashboards, P&L, and balance sheets                  |
| **Tax**            | VAT, income tax, and tourist tax                     |
| **PDF Validation** | Check Google Drive links                             |
| **Admin**          | Settings and user management _(administrators only)_ |

## Automatic sign-out

myAdmin protects your session on a shared or unattended computer. You don't need to configure anything.

| Situation | What happens |
| --- | --- |
| 60 minutes without activity | Five minutes beforehand a dialog appears with a countdown. Choose **Stay signed in** to keep working; without action you are signed out automatically. |
| Session older than 24 hours | You are signed out even if you were active the whole time. Sign in again afterwards. |
| Tab closed and reopened later | If you were away longer than 60 minutes you go straight to the login screen — even when the tab was closed all that time. |
| Entering a trip on your phone | A half-completed trip is kept while you stay signed in (for example after reloading the page). Signing out — by you or automatically — clears the draft, so no trip data is left behind. |

!!! info "Why automatic sign-out?"
    A computer that isn't locked is the most common way someone else ends up working with your permissions. Automatic sign-out limits that.

### Sign out everywhere

Lost your device, or suspect someone else is signed in?

1. Click your name in the top right.
2. Choose **Logout**.
3. Choose **Log out everywhere** in the dialog.

Every session on all your devices is ended. Choose **This device** if you only want to sign out here.

!!! warning "What automatic sign-out does not do"
    Signing out ends your sessions, but it cannot undo a login token that has already been stolen. If you suspect someone else has access, choose **Log out everywhere**, revoke any passkeys you no longer trust via **Settings → Passkeys**, and tell your administrator. The activity timestamp kept in your browser can be altered by anyone with access to that browser: it is a hygiene measure, not a security boundary.

## Tips

- Use the **search function** in the menu to quickly navigate to a module
- Click the :material-help-circle: icon in the top-right of any page for contextual help
- No passkey on this device? Choose **"Email me a code"** on the login screen, then create a passkey
- After 60 minutes without activity you are signed out automatically — see [Automatic sign-out](#automatic-sign-out)

## Next step

Now that you're logged in, set up your modules: [Setting Up Modules](onboarding.md)

## Troubleshooting

| Problem                  | Cause                    | Solution                                                                       |
| ------------------------ | ------------------------ | ------------------------------------------------------------------------------ |
| No passkey on this device | No passkey created here yet | Choose **"Email me a code"**, sign in, then choose **"Create passkey"**        |
| Can't sign in            | Code expired or entered incorrectly | Request a new code; check your email address (and your spam folder)    |
| Passkey sign-in failed   | The passkey belongs to another account or was revoked | Sign in with an email code and create a new passkey on this device |
| Page won't load          | Network issue            | Check your internet connection and refresh the page                            |
| No modules visible       | Insufficient permissions | Contact your administrator for the correct permissions                       |
| Signed out unexpectedly  | 60 minutes idle, or the session is older than 24 hours | Sign in again. A half-completed trip is cleared on sign-out, so enter it again |
