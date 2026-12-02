/**
 * The ONE field-model core shared by the two field-driven forms.
 *
 * The authenticated Members add/edit modals (`components/members/fieldForm*`) and the PUBLIC
 * member-application form (`components/public/application/applicationForm.model`) render the SAME
 * authored field config, so they must agree on its two load-bearing rules:
 *
 *  1. **`show_when` visibility** — a map `{ controllingKey: expected }` (implicit AND) evaluated
 *     against the flat form values, identical to the server's `evaluate_show_when`;
 *  2. **the FLAT form state** — one string per field, keyed by the field's own `key`, so every
 *     control is controlled from first render.
 *
 * They used to carry a copy each (the public model's docstring admitted it "deliberately mirrors"
 * the members helpers) — exactly the "two models of the same field" shape spec `03b
 * (admin-driven-field-form-model)` set out to remove: a fix to the predicate in one renderer could
 * silently leave the other behind. Both modules now re-export from here.
 *
 * The planes differ ONLY in where a seeded value comes from — the public form starts blank (a new
 * application), the members form starts from the member being edited (plus the always-present
 * `region` scope key, which its caller adds). That difference is expressed by the optional
 * `valueOf` reader, never by a second implementation.
 */

/** The minimum a form-model field must expose: its identity, the flat form-state key. */
export interface FieldKeyed {
  /** Bare key for the members form, DOTTED key for the public application form. */
  readonly key: string;
}

/**
 * Evaluate a field's `show_when` condition against the current flat form values.
 *
 * Convention (shared verbatim with the server's `evaluate_show_when`): `show_when` is a map of
 * `{ controllingKey: expected }`, ALL of which must hold (implicit AND). `expected` may be a
 * single scalar (the value must equal it) or an array (the value must be one of them). A
 * controlling key is looked up in the flat values — exact key first, then its bare tail (a dotted
 * `membership.membership_type` matches a flat `membership_type`). An absent/empty `show_when`
 * means the field is always shown. Both sides are compared in string form, so a numeric `2024`
 * and a submitted `"2024"` agree.
 */
export function evaluateShowWhen(
  showWhen: Record<string, unknown> | null | undefined,
  values: Record<string, unknown>,
): boolean {
  if (!showWhen) return true;
  for (const [key, expected] of Object.entries(showWhen)) {
    const actual = lookupValue(values, key);
    if (Array.isArray(expected)) {
      if (!expected.map(String).includes(String(actual))) return false;
    } else if (String(actual) !== String(expected)) {
      return false;
    }
  }
  return true;
}

/** Look up a (possibly dotted) controlling key in the flat values, tolerant of the bare tail. */
function lookupValue(values: Record<string, unknown>, key: string): unknown {
  if (key in values) return values[key];
  if (key.includes('.')) {
    const tail = key.slice(key.lastIndexOf('.') + 1);
    if (tail in values) return values[tail];
  }
  return undefined;
}

/**
 * Build the flat form state: one entry per field, keyed by `field.key`, always a string.
 *
 * @param fields The rendered field set (members: resolved config; public: the application subset).
 * @param valueOf Optional seed reader for one field. Omitted = a blank create form (the public
 *   application form: every control starts empty). A `null`/`undefined` seed becomes `''`, and any
 *   other value is rendered through `String(...)` so numeric/boolean fields still bind to a text
 *   control.
 */
export function buildInitialValues<F extends FieldKeyed>(
  fields: readonly F[],
  valueOf?: (field: F) => unknown,
): Record<string, string> {
  const values: Record<string, string> = {};
  for (const field of fields) {
    const raw = valueOf ? valueOf(field) : '';
    values[field.key] = raw == null ? '' : String(raw);
  }
  return values;
}
