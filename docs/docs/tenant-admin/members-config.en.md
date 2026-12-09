# Member configuration

> Configure the fields, groups and scope dimensions of your member administration — and see whether your changes have reached the application.

## Overview

In the **Members → Field configuration** tab, you as Tenant Admin decide how members are recorded: which fields exist, which functional groups they sit in, in what order they appear, what labels they carry, and which **scope dimensions** (for example *region*) you use to fence members off.

The fields are not fixed. Every organization builds its own field configuration from the **platform base** (the fixed fields) plus its **own additions**. A field you add yourself can later be removed or hidden; a base field can be adjusted but not taken out.

!!! info
The configuration you build here determines what the [application form](../members/application-form.md) looks like **and** which columns you can choose in the member overviews. See [Filtering & views](../members/filters-and-views.md).

## What you need

- The `Tenant_Admin` role
- A selected tenant/administration

## What you manage here

| Part                | What it does                                                            |
| ------------------- | ----------------------------------------------------------------------- |
| Functional groups   | The sections in which fields appear on the form and in the overviews     |
| Fields              | Add new fields, adjust or hide existing ones                            |
| Field attributes    | Type, required, per-language label, option list, default value           |
| Scope dimensions    | The dimensions (for example *region*) on which you fence off access     |

!!! tip
A **scope dimension** ties a field to access: you assign values per user, and that user only sees the members within those values. Without an assignment a user sees no members.

## The projection status

Above the field configuration sits the **Projection status** block. Your changes are not only stored, they are also carried through to the application that shows your members. The block shows, per data type, whether that hand-over succeeded:

| Row                     | What it shows                                                              |
| ----------------------- | -------------------------------------------------------------------------- |
| **User roles**          | Your users' role assignments (who may administer which member administration) |
| **User scope**          | The scope assignments per user and per dimension (for example *Region*)      |

Each row shows one of three states:

| Status              | Meaning                                                                                        |
| ------------------- | ---------------------------------------------------------------------------------------------- |
| **Delivered**       | Everything expected has arrived. Nothing is behind.                                              |
| **Behind**          | Part has not arrived yet. You see `arrived / expected` with the number of missing, stale and orphaned assignments. |
| **Not yet delivered** | Something is expected, but nothing has arrived yet.                                            |

Under **User scope** you also see, per dimension, how many assignments have arrived. Each dimension
appears under **the name you gave it yourself** (for example *Region*), never its technical key. A
dimension without its own name appears in a **readable form** (for example *Region* instead of
`region`). So you see at a glance **which** dimension is lagging instead of only a total.

!!! info
If the **loaded version** line is absent for a row, no version is available there (for example
because that data carries no timestamp). That is not an error: the *Delivered* / *Behind* status
still stands.

!!! info
If the block is absent entirely, the status is not available at that moment. In that case nothing is deliberately claimed: you see neither a false "delivered" nor a false "not yet delivered".

## What to do when something is behind

1. **Wait a moment.** Assignments are carried through automatically as soon as you save; usually within seconds.
2. **Reload the page** to fetch the status again.
3. **Still showing *Behind*?** Ask your SysAdmin to run a **projection re-sync** for your tenant. That pushes all assignments through again.
4. **Does it keep coming back?** Report it with the row and the number you see; the cause may sit in the assignment itself.

!!! warning
An **orphaned** assignment is one you have withdrawn but which is still present in the application. As long as it is not cleaned up, a user can **still hold access** to members you no longer intend for them. If you withdraw a scope, check that the status afterwards reads *Delivered*.

## See also

- [Member administration — overview](../members/index.md)
- [Configuring the application form](../members/application-form-builder.md)
- [Filtering & views](../members/filters-and-views.md)
- [Sending & delivery](../members/delivery.md)
- [Sender verification](sender-verification.md)