/**
 * Error-narrowing helpers.
 *
 * `catch (error: any)` throws away the fact that a caught value is `unknown`
 * (it can be anything at all). These helpers read a safe, human-readable message
 * off an `unknown` WITHOUT a cast to `any`, so callers can write:
 *
 * ```ts
 * } catch (error) {
 *   toast({ description: getErrorMessage(error, 'Failed to save') });
 * }
 * ```
 *
 * @module utils/errorUtils
 */

/**
 * Read a human-readable message off an unknown thrown value.
 *
 * @param error    The caught value (typed `unknown`, per `useUnknownInCatchVariables`).
 * @param fallback Returned when `error` carries no usable message.
 * @returns        The error's message, or `fallback`.
 */
export function getErrorMessage(error: unknown, fallback = 'Unexpected error'): string {
  if (error instanceof Error && error.message) return error.message;
  if (typeof error === 'string' && error) return error;
  return fallback;
}
