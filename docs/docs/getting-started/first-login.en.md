# First Login

> Logging into myAdmin and finding your way around.

## Overview

myAdmin uses AWS Cognito for authentication. You'll receive login credentials from your administrator and can get started right away.

## What You'll Need

- A modern web browser (Chrome, Firefox, Edge, or Safari)
- Your username and password (received from your administrator)

## Step by Step

### 1. Open myAdmin

Go to the URL provided by your administrator. You'll see the login screen.

![Login screen](../assets/images/getting-started/login.png){ width="400" }

### 2. Log in

Enter your username and password and click **Log in**.

!!! info
On your first login, you may be asked to change your password. Choose a strong password you can remember.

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
    Signing out ends your sessions, but it cannot undo a login token that has already been stolen. If you suspect your credentials were compromised, choose **Log out everywhere**, change your password and tell your administrator. The activity timestamp kept in your browser can be altered by anyone with access to that browser: it is a hygiene measure, not a security boundary.

## Tips

- Use the **search function** in the menu to quickly navigate to a module
- Click the :material-help-circle: icon in the top-right of any page for contextual help
- After 60 minutes without activity you are signed out automatically — see [Automatic sign-out](#automatic-sign-out)

## Next step

Now that you're logged in, set up your modules: [Setting Up Modules](onboarding.md)

## Troubleshooting

| Problem            | Cause                    | Solution                                               |
| ------------------ | ------------------------ | ------------------------------------------------------ |
| Can't log in       | Wrong password           | Use "Forgot password" or contact your administrator    |
| Page won't load    | Network issue            | Check your internet connection and refresh the page    |
| No modules visible | Insufficient permissions | Contact your administrator for the correct permissions |
| Signed out unexpectedly | 60 minutes idle, or the session is older than 24 hours | Sign in again. A half-completed trip is cleared on sign-out, so enter it again |
