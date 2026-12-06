# Design Document

## bugfix: mail compose honesty — implementation

- Requirements: [`requirements.md`](requirements.md). Tasks: [`tasks.md`](tasks.md).
- Planes touched: **frontend** (copy + one extracted predicate) and **SAM** (one enqueue-time rejection).

## D1 — one predicate, two consumers (R1)

`useMemberMailCompose.ts:205` decides the mode with
`const toFixed = externalEmails.length > 0 || attachment !== null;`. Extract it:

```ts
export function isBroadcastSend(externalCount: number, hasAttachment: boolean): boolean {
  return externalCount > 0 || hasAttachment;
}
```

`buildAdHocBody` and the new summary builder both call it, so a future change to the mode rule cannot leave
the dialog lying. The summary is a pure function in the same module (testable without rendering):

- broadcast → `t(T.summaryBroadcast, {count: externalEmails.length})`
- fan-out → `t(T.summaryPerRecipient, {count: recipientEmails.length})`

with nl/en strings; the old `recipientEmails.length + externalEmails.length` sum is deleted.

## D2 — the false BCC claim (R2)

Delete the sentence from the `MemberMailCompose.tsx` header comment; grep the docs for the same claim in
the same change. Behaviour untouched.

## D3 — reject the ignored field (R3)

In `ExecuteAndDeliverService.send_ad_hoc`, inside the existing per-mode shape validation
(`execute_and_deliver.py` ~:313-325):

```python
if body.mode == DELIVERY_MODE_PER_RECIPIENT and any(
    isinstance(r, str) and r.strip() for r in body.recipients
):
    raise AdHocMailInvalid(
        "a per-recipient send addresses the rows; 'recipients' is a to_fixed input "
        "(pass the address list with mode 'to_fixed', or drop it)"
    )
```

- 422 via the existing `AdHocMailInvalid` mapping; **nothing enqueued, no mailrun row**.
- `_delivery_models.AdHocMailBody.recipients` docstring updated to state the rejection.
- Frontend unaffected (it never sends that combination — asserted by a FE test in the same change, so the
  contract is pinned on both sides).

## Testing

| Plane | File | Case |
| --- | --- | --- |
| FE | `MemberMailCompose.test.tsx` | summary copy for 0 typed / N typed; no member+external sum; FE never sends `recipients` with `per_recipient` |
| SAM | `sam/tests/test_ad_hoc_mail_send.py` | 422 for the combination; queue empty; valid `to_fixed` still works |
| SAM | `sam/tests/test_ad_hoc_mail_route.py` | the route maps it to a caller-safe 4xx |
