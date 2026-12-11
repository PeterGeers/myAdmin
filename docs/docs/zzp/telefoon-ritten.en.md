# Recording trips on a paired device

> Your phone is paired to one vehicle: record trips on the road without signing in.

## Overview

On a **paired device** the same form as the [Quick entry](snelle-invoer.md) screen opens, at the app's own
address: `/zzp/ritten/quick`. You do not sign in there: the device uses its own access key — see
[Pairing devices](apparaten.md). That is what lets you keep recording trips after your app session has
expired, which is exactly when you are on the road.

!!! info "Same screen, one form"
    You fill in exactly the same form as in the app: vehicle, from address, odometer, category, trip
    purpose, Klant and route presets. The vehicle this device is paired to is already selected; if you
    drive another car from your administration that day, pick it in the list.

## Keeping it working (in short)

*Keep this with the phone you use for trips.*

**What you have to do:** nothing, as long as you use the same phone and it stays **paired**.

**The pairing expires after 180 days.** After that the screen asks you to pair again.

- Only **pairing again** gives a new 180 days. Using the app does **not** extend it.
- The end date is visible in the app: Trip registration → **Paired devices**.

**Pairing again (± 2 minutes):**

1. Sign in to myAdmin **on that device**.
2. Open **ZZP → Trip registration**.
3. Choose **Pair this device**, pick the same vehicle and confirm.
4. Trips still waiting (no signal) then go out with **Send now**.

**Another device?** Pair the same vehicle on your new phone. The old device is automatically
**revoked** and can no longer record anything — no separate cleanup is needed. Trips left in the old
phone's queue are **not** sent: send them before switching, or enter them again.

**You can pair at most 5 devices per administration.**

**Phone lost?** Revoke the pairing from another device: Trip registration → the device → **Revoke**.
Whatever was already sent stays in your records.

## Opening it on your phone

1. Open on the paired phone:

    ```
    https://[your-domain]/zzp/ritten/quick
    ```

2. Add it to your home screen (iOS: **Add to Home Screen** via the share icon; Android: **Add to Home
   screen** via the ⋮ menu), so you open it as an app icon.
3. The screen checks the pairing. If it is valid, you go straight to the form.

!!! warning "Not paired (any more)?"
    If you see *This device is not (or no longer) paired*, the key has been revoked or has expired.
    Re-pair it: sign in to the app **on this device** and choose **Pair this device** in the trip log.
    After that you can continue here.

## Recording a trip

1. The **vehicle** is already right: it is the car this device is paired to. Driving a different car that
   day? Pick it in the list.
2. The **from address** and **odometer** are already filled in whenever possible, from your previous trip.
3. Fill in the **trip purpose** and the **to address**. Don't know the address? The **GPS button** fills
   the to-field only. The **Klant** note is optional.
4. Fill in the **end odometer** (read it off your dashboard) and choose the **category**.
5. Confirm. The trip is in your trip log immediately.

!!! tip "Clients and projects"
    The **Klant** note can be filled in here too (it travels with the trip). Linking a **project** is
    done in the app.

## No signal? The trip waits on your device

If the trip cannot be sent (no signal in a tunnel or car park), it stays **on this device** and is sent
automatically as soon as there is a connection again.

- Below the form you see how many trips are still waiting.
- **Send now** retries immediately.
- You may close the screen or the browser: the queue is kept and resumes where it left off.

!!! warning "Never booked twice"
    Every trip gets its own number when you record it. If the same trip is sent twice (for instance because
    your network dropped), it lands in your records **once**.

## What this screen cannot do

| Can | Cannot |
| --- | --- |
| Record trips, even without a connection | Link a project |
| Route presets, category, purpose and the Klant note | View, edit or delete trips |
| Prefill from/odometer, GPS for the to-address | Reports, export or invoices |

## Pairing revoked or expired

- Waiting trips are **not** sent — they stay on the device until you pair again.
- Pair again (see above), then send the queue with **Send now**.
- Device lost or no longer yours? Revoke the pairing from another device
  (see [Pairing devices](apparaten.md)) and leave the queue as it is.

## Troubleshooting

| Problem | Cause | Fix |
| --- | --- | --- |
| The screen asks you to pair again | Pairing revoked, or the key expired | Pair again in the app, on this device |
| A trip stays in the queue | No (or temporarily no) connection | Check your connection and tap **Send now** |
| GPS fills the wrong field | GPS works for the to-address only | Fill the from address from the odometer, or type it |
| The vehicle is not the one you expect | This device is paired to a different vehicle | Pick the right vehicle in the list at the top of the screen — no re-pairing needed |

## See also

- [Pairing devices](apparaten.md) — pairing, revoking, and what a key may and may not do
- [Quick entry](snelle-invoer.md) — the same screen, but signed in to the app
- [Trip registration](rittenregistratie.md) — correcting and looking up trips in the app
