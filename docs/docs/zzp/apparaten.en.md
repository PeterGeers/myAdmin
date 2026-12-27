# Pairing devices

> Pair your phone with a vehicle, so you can record trips on the road without logging in again.

## What pairing is

Pairing turns your phone into a **paired device**: it receives its own access key for one vehicle. That key
belongs to your administration and to that vehicle — not to a browser session. You do it once, on the device
itself, while you are logged in there.

## Pairing this device

1. Log in on the device you want to pair (your phone).
2. Open **ZZP → Rittenregistratie**.
3. Choose **Dit apparaat koppelen** (pair this device) at the top right.
4. Give the device a recognisable name (for example *My phone*) and pick the vehicle.
5. Confirm. The device now appears in the **Paired devices** list.

!!! info "One device per vehicle"
    A vehicle has one active paired device. Pairing the same vehicle again (for example on your new phone)
    automatically revokes the previous device, which can no longer record anything. The old pairing stays
    visible in the list with the state *Revoked*.

## What the pairing does and does not do

| Does | Does not |
| --- | --- |
| One access key per vehicle, tied to your administration | It is not a full login: the key gives no access to the system, your roles or other modules |
| Revoking is immediate: the device stops working | The key cannot read or change anything in your trip records |
| You see each device's name, vehicle, pairing date and last use | The key does not expire within a working day |

!!! note "Now also login-free entry"
    Pairing records which device belongs to which vehicle. On a paired device you can now also **record
    trips without signing in** — see [Recording trips on a paired device](telefoon-ritten.md). The
    ordinary [Quick entry](snelle-invoer.md) in the app remains as it is.

## Unpairing

- **This device:** open **Rittenregistratie → Dit apparaat koppelen** and choose **Koppeling opheffen**
  (unpair). The key is removed from this device and the pairing is revoked.
- **Another device:** open the **Paired devices** list and choose **Revoke** for that device.

## Phone lost or stolen

1. Log in on another device (your laptop, for example).
2. Open **ZZP → Rittenregistratie → Dit apparaat koppelen**.
3. Choose **Revoke** for the lost device.

The device stops working from that moment. You do not need to change how you sign in: the pairing is
separate from your credentials. If you suspect someone else has access to your account, choose
**Log out everywhere** and revoke any passkeys you no longer trust via **Settings → Passkeys**.

!!! warning "The key lives on the device"
    The access key is kept in the device's browser. Anyone who gets the device unlocked can read it.
    Revoking is therefore the measure that counts — not clearing the browser data.