/**
 * Members PROJECTION status banner (Members/05).
 *
 * Shows, per record class, whether what the MySQL system of record says should be projected has
 * actually reached the module's governance projection:
 *
 *   - `roles`        — per-user role grants (`role#<email>#<role>`, source `user_tenant_roles`)
 *   - `scope_grants` — per-user scope grants (`scopegrant#<email>#<dimension>`, `user_tenant_scope`)
 *
 * These are the only two classes still projected from the Flask plane. The `config#*` rows are
 * authored by the SAM module itself (Members/02 + 04), so presenting them as "projections" was
 * vacuous — this banner deliberately does not (the module's loaded config version still rides
 * `FieldConfig.config_status` for support/diagnostics).
 *
 * Presentation-only. It renders the server's verdict (`in_sync`) and claims NOTHING when the
 * status is unavailable (fetch failure, or a backend that predates the endpoint → `null`), so a
 * blocked status read can never masquerade as "everything is delivered" or "nothing is delivered".
 * The banner never triggers a sync; the remedy for drift stays the operator action
 * `POST /api/tenant-admin/projection/resync`.
 */
import React from 'react';
import { Badge, Box, HStack, Text, VStack } from '@chakra-ui/react';
import type {
  ProjectionStatus,
  RecordClassStatus,
} from '../../../types/members/projectionStatus';

export interface MembersProjectionStatusProps {
  /**
   * The `GET /api/tenant-admin/projection/status` payload, or `null`/`undefined` when the status
   * is unavailable (best-effort fetch, or a backend build that predates the endpoint).
   */
  status?: ProjectionStatus | null;
  /** UI language for the inline labels (matches the editor's `lang` convention). */
  lang: 'nl' | 'en';
}

/** Known class labels; an unknown class id falls back to its raw id (never a blank row). */
const CLASS_LABELS: Record<string, { nl: string; en: string }> = {
  roles: { nl: 'Gebruikers rollen', en: 'User roles' },
  scope_grants: { nl: 'Gebruikers scope', en: 'User scope' },
};

/** Preferred render order; any further class the server reports follows in payload order. */
const CLASS_ORDER = ['roles', 'scope_grants'];

/**
 * Render a version marker with an EXPLICIT timezone so it can't be misread.
 *
 * The projected version is a monotonic marker that, for these rows, is a UTC ISO-8601 timestamp
 * — stored WITHOUT a `Z`, but it IS UTC (the Flask builder derives it from `updated_at`, a UTC
 * column). Shown raw, a viewer in a non-UTC zone (e.g. CEST = UTC+2) reads it as local time and
 * thinks a fresh projection is stale. So we label it `UTC` and, when it parses as a timestamp,
 * also show the viewer's LOCAL equivalent + zone abbreviation. A non-timestamp version (e.g. an
 * integer counter) is returned as-is with no timezone claim.
 */
function formatVersion(version: string | number): string {
  const raw = String(version);
  const looksIso = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(raw);
  if (!looksIso) return raw;
  const asUtc = raw.endsWith('Z') ? raw : `${raw}Z`;
  const d = new Date(asUtc);
  if (Number.isNaN(d.getTime())) return `${raw} UTC`;
  const local = d.toLocaleString(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    timeZoneName: 'short',
  });
  return `${raw} UTC (${local})`;
}

/** Ordered class ids: the known order first, then anything else the server reported. */
function orderClassIds(classes: Record<string, RecordClassStatus>): string[] {
  const known = CLASS_ORDER.filter((id) => id in classes);
  const extra = Object.keys(classes).filter((id) => !CLASS_ORDER.includes(id));
  return [...known, ...extra];
}

/** Human-readable drift detail for one class, in the active language (only non-zero counts). */
function driftDetail(cls: RecordClassStatus, lang: 'nl' | 'en'): string {
  const parts = [
    cls.missing > 0 ? `${cls.missing} ${lang === 'nl' ? 'ontbrekend' : 'missing'}` : null,
    cls.stale > 0 ? `${cls.stale} ${lang === 'nl' ? 'verouderd' : 'stale'}` : null,
    cls.orphaned > 0 ? `${cls.orphaned} ${lang === 'nl' ? 'verweesd' : 'orphaned'}` : null,
  ].filter((part): part is string => part !== null);
  return parts.join(', ');
}

/**
 * A dimension row is shown under the TENANT's own wording, and never as a bare storage token.
 *
 * Resolution order mirrors the platform label rule (steering 38 rule 6): the active locale →
 * `en` → `nl` → a READABLE form of the key ("region" → "Region", "aantal_kamers" → "Aantal
 * kamers"). The humanised fallback matters in practice: a dimension whose `config#scope` entry
 * carries no label (authored before label carry-through, or derived from an unlabelled field) would
 * otherwise render as `region`, which told the admin nothing next to "Gebruikers scope".
 */
function humaniseKey(key: string): string {
  const spaced = key.replace(/[_-]+/g, ' ').trim();
  if (!spaced) return key;
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

function resolveDimensionLabel(
  counts: { label?: Record<string, string> },
  dimensionKey: string,
  lang: 'nl' | 'en',
): string {
  const label = counts.label;
  if (!label) return humaniseKey(dimensionKey);
  return label[lang] || label.en || label.nl || humaniseKey(dimensionKey);
}

export const MembersProjectionStatus: React.FC<MembersProjectionStatusProps> = ({
  status,
  lang,
}) => {
  const classes = status?.record_classes;
  // Status unavailable (older backend build, or the best-effort fetch failed): claim nothing.
  if (!classes || Object.keys(classes).length === 0) {
    return null;
  }

  const title = lang === 'nl' ? 'Projectiestatus' : 'Projection status';
  const delivered = lang === 'nl' ? 'Geleverd' : 'Delivered';
  const behind = lang === 'nl' ? 'Achter' : 'Behind';
  const notDelivered = lang === 'nl' ? 'Nog niet geleverd' : 'Not yet delivered';
  const loadedPrefix = lang === 'nl' ? 'geladen versie' : 'loaded version';

  return (
    <Box
      data-testid="members-projection-status"
      mb={4}
      p={3}
      borderWidth="1px"
      borderColor="gray.700"
      borderRadius="md"
      bg="gray.900"
    >
      <Text fontSize="sm" color="gray.400" mb={2}>
        {title}
      </Text>
      <VStack align="stretch" spacing={1}>
        {orderClassIds(classes).map((classId) => {
          const cls = classes[classId];
          if (!cls) return null;
          const label = CLASS_LABELS[classId]?.[lang] ?? classId;
          const isDrift = !cls.in_sync;
          const isNotYetDelivered = cls.expected > 0 && cls.delivered === 0;
          const badgeText = !isDrift
            ? delivered
            : isNotYetDelivered
              ? notDelivered
              : behind;
          const detail = isDrift ? driftDetail(cls, lang) : '';
          const dimensions = cls.dimensions ? Object.entries(cls.dimensions) : [];
          return (
            <Box key={classId} data-testid={`members-projection-status-${classId}`}>
              <HStack justify="space-between" align="flex-start">
                <Text fontSize="sm" color="gray.200">
                  {label}
                </Text>
                <HStack spacing={2}>
                  {isDrift && detail && (
                    <Text
                      fontSize="xs"
                      color="yellow.300"
                      data-testid={`members-projection-status-${classId}-counts`}
                    >
                      {cls.delivered} / {cls.expected} — {detail}
                    </Text>
                  )}
                  {cls.version_max !== null && cls.version_max !== undefined && (
                    <Text
                      fontSize="xs"
                      color="gray.500"
                      data-testid={`members-projection-status-${classId}-version`}
                    >
                      {loadedPrefix}: {formatVersion(cls.version_max)}
                    </Text>
                  )}
                  <Badge
                    colorScheme={isDrift ? 'yellow' : 'green'}
                    data-testid={`members-projection-status-${classId}-badge`}
                  >
                    {badgeText}
                  </Badge>
                </HStack>
              </HStack>
              {dimensions.length > 0 && (
                <VStack
                  align="stretch"
                  spacing={0}
                  pl={3}
                  data-testid={`members-projection-status-${classId}-dimensions`}
                >
                  {dimensions.map(([dimension, counts]) => (
                    <HStack
                      key={dimension}
                      justify="space-between"
                      data-testid={`members-projection-status-${classId}-dim-${dimension}`}
                    >
                      <Text fontSize="xs" color="gray.400">
                        {resolveDimensionLabel(counts, dimension, lang)}
                      </Text>
                      <Text
                        fontSize="xs"
                        color={counts.delivered === counts.expected ? 'gray.500' : 'yellow.300'}
                      >
                        {counts.delivered} / {counts.expected}
                      </Text>
                    </HStack>
                  ))}
                </VStack>
              )}
            </Box>
          );
        })}
      </VStack>
    </Box>
  );
};

export default MembersProjectionStatus;