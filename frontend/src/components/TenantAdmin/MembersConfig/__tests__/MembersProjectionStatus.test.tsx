/**
 * Tests for the Members PROJECTION status banner (Members/05).
 *
 * The banner is presentation-only: it renders the server's delivered-vs-expected verdict for the
 * record classes that are actually projected from the Flask plane (`roles`, `scope_grants`) and
 * claims NOTHING when the status is unavailable.
 *
 * The regression this suite pins hardest: a `config#*` id (`fields` / `scope` / `mail`) can NEVER
 * appear as a banner row — those rows are SAM-authored (no projection step since Members/04), and
 * showing them as "delivered" was the defect the spec fixes.
 */
import React from 'react';
import { render, screen, within } from '../../../../test-utils';
import { MembersProjectionStatus } from '../MembersProjectionStatus';
import type { ProjectionStatus } from '../../../../types/members/projectionStatus';

const IN_SYNC: ProjectionStatus = {
  module: 'MEMBERS',
  as_of: '2026-12-09T15:00:00+00:00',
  record_classes: {
    roles: {
      expected: 2,
      delivered: 2,
      missing: 0,
      stale: 0,
      orphaned: 0,
      in_sync: true,
      version_max: '2026-12-01T09:12:44',
    },
    scope_grants: {
      expected: 1,
      delivered: 1,
      missing: 0,
      stale: 0,
      orphaned: 0,
      in_sync: true,
      version_max: 3,
      dimensions: {
        region: { label: { nl: 'Regio', en: 'Region' }, expected: 1, delivered: 1 },
      },
    },
  },
};

const DRIFT: ProjectionStatus = {
  ...IN_SYNC,
  record_classes: {
    roles: {
      expected: 3,
      delivered: 2,
      missing: 1,
      stale: 1,
      orphaned: 0,
      in_sync: false,
      version_max: '2026-12-01T09:12:44',
    },
    scope_grants: {
      expected: 2,
      delivered: 0,
      missing: 2,
      stale: 0,
      orphaned: 1,
      in_sync: false,
      version_max: null,
      dimensions: {
        region: {
          label: { nl: 'Regio', en: 'Region' },
          expected: 1,
          delivered: 0,
        },
        team: { label: { nl: 'Ploeg', en: 'Team' }, expected: 1, delivered: 0 },
      },
    },
  },
};

describe('MembersProjectionStatus', () => {
  it('renders nothing when the status is unavailable (null)', () => {
    const { container } = render(<MembersProjectionStatus status={null} lang="en" />);
    expect(container.firstChild).toBeNull();
    expect(screen.queryByTestId('members-projection-status')).not.toBeInTheDocument();
  });

  it('renders nothing when status is undefined', () => {
    const { container } = render(<MembersProjectionStatus lang="en" />);
    expect(container.firstChild).toBeNull();
  });

  it('renders nothing when the payload carries no record classes', () => {
    const { container } = render(
      <MembersProjectionStatus status={{ record_classes: {} }} lang="en" />,
    );
    expect(container.firstChild).toBeNull();
  });

  it('shows Delivered for the two projected classes when they are in sync', () => {
    render(<MembersProjectionStatus status={IN_SYNC} lang="en" />);

    const roles = screen.getByTestId('members-projection-status-roles');
    expect(within(roles).getByText('User roles')).toBeInTheDocument();
    expect(screen.getByTestId('members-projection-status-roles-badge')).toHaveTextContent(
      'Delivered',
    );

    const grants = screen.getByTestId('members-projection-status-scope_grants');
    expect(within(grants).getByText('User scope')).toBeInTheDocument();
    expect(screen.getByTestId('members-projection-status-scope_grants-badge')).toHaveTextContent(
      'Delivered',
    );

    // Neither class renders a drift count line when in sync.
    expect(
      screen.queryByTestId('members-projection-status-roles-counts'),
    ).not.toBeInTheDocument();
  });

  it('NEVER renders a config#* row as a projection (regression: the original defect)', () => {
    // The legacy banner rendered `fields` / `scope` / `mail` from `config_status`. Those rows are
    // SAM-authored and have no projection step, so a status payload that (wrongly) carried them
    // must not surface them here either.
    const legacyShaped = {
      record_classes: IN_SYNC.record_classes,
    } as unknown as ProjectionStatus;
    render(<MembersProjectionStatus status={legacyShaped} lang="en" />);

    for (const configId of ['fields', 'scope', 'mail', 'views']) {
      expect(
        screen.queryByTestId(`members-projection-status-${configId}`),
      ).not.toBeInTheDocument();
    }
    expect(screen.queryByText('Veldoverlay')).not.toBeInTheDocument();
    expect(screen.queryByText('E-mail')).not.toBeInTheDocument();
    expect(screen.queryByText('Scope-dimensies')).not.toBeInTheDocument();
  });
});
describe('MembersProjectionStatus — drift', () => {
  it('shows Behind with delivered/expected counts and the breakdown', () => {
    render(<MembersProjectionStatus status={DRIFT} lang="en" />);

    expect(screen.getByTestId('members-projection-status-roles-badge')).toHaveTextContent(
      'Behind',
    );
    const counts = screen.getByTestId('members-projection-status-roles-counts');
    expect(counts).toHaveTextContent('2 / 3');
    expect(counts).toHaveTextContent('1 missing');
    expect(counts).toHaveTextContent('1 stale');
  });

  it('shows Not yet delivered when nothing of an expected class has arrived', () => {
    render(<MembersProjectionStatus status={DRIFT} lang="en" />);
    expect(
      screen.getByTestId('members-projection-status-scope_grants-badge'),
    ).toHaveTextContent('Not yet delivered');
    // Orphaned residue is surfaced too — it still grants access until the reconcile deletes it.
    expect(
      screen.getByTestId('members-projection-status-scope_grants-counts'),
    ).toHaveTextContent('1 orphaned');
  });

  it('renders a per-dimension delivered/expected sub-row', () => {
    render(<MembersProjectionStatus status={DRIFT} lang="en" />);
    expect(
      screen.getByTestId('members-projection-status-scope_grants-dimensions'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('members-projection-status-scope_grants-dim-region'),
    ).toHaveTextContent('0 / 1');
    expect(
      screen.getByTestId('members-projection-status-scope_grants-dim-team'),
    ).toHaveTextContent('0 / 1');
  });

  it('renders Dutch labels when lang is nl', () => {
    render(<MembersProjectionStatus status={DRIFT} lang="nl" />);
    expect(screen.getByText('Projectiestatus')).toBeInTheDocument();
    expect(screen.getByText('Gebruikers rollen')).toBeInTheDocument();
    expect(screen.getByText('Gebruikers scope')).toBeInTheDocument();
    expect(
      screen.getByTestId('members-projection-status-roles-badge'),
    ).toHaveTextContent('Achter');
    expect(
      screen.getByTestId('members-projection-status-scope_grants-badge'),
    ).toHaveTextContent('Nog niet geleverd');
  });
});

describe('MembersProjectionStatus — version marker', () => {
  it('labels a timestamp version as UTC to prevent local-time misreading (regression)', () => {
    render(<MembersProjectionStatus status={IN_SYNC} lang="en" />);
    const versionNode = screen.getByTestId('members-projection-status-roles-version');
    expect(versionNode).toHaveTextContent('2026-12-01T09:12:44 UTC');
  });

  it('does NOT attach a timezone label to a non-timestamp (integer) version', () => {
    render(<MembersProjectionStatus status={IN_SYNC} lang="en" />);
    const versionNode = screen.getByTestId('members-projection-status-scope_grants-version');
    expect(versionNode).toHaveTextContent('loaded version: 3');
    expect(versionNode).not.toHaveTextContent('UTC');
  });

  it('omits the version line when the class has no delivered version', () => {
    render(<MembersProjectionStatus status={DRIFT} lang="en" />);
    expect(
      screen.queryByTestId('members-projection-status-scope_grants-version'),
    ).not.toBeInTheDocument();
  });

  it('renders an unknown class id with its raw id, never a blank row', () => {
    const withUnknown: ProjectionStatus = {
      record_classes: {
        ...IN_SYNC.record_classes,
        future_class: {
          expected: 1,
          delivered: 1,
          missing: 0,
          stale: 0,
          orphaned: 0,
          in_sync: true,
          version_max: null,
        },
      },
    };
    render(<MembersProjectionStatus status={withUnknown} lang="en" />);
    expect(screen.getByTestId('members-projection-status-future_class')).toHaveTextContent(
      'future_class',
    );
  });
describe('MembersProjectionStatus — dimension labels', () => {
  it('renders the tenant label instead of the raw dimension key', () => {
    render(<MembersProjectionStatus status={DRIFT} lang="en" />);
    const region = screen.getByTestId('members-projection-status-scope_grants-dim-region');
    expect(within(region).getByText('Region')).toBeInTheDocument();
    // The storage key alone told an admin nothing — it must not be what is shown.
    expect(within(region).queryByText('region')).not.toBeInTheDocument();
  });

  it('renders the Dutch label when lang is nl', () => {
    render(<MembersProjectionStatus status={DRIFT} lang="nl" />);
    const region = screen.getByTestId('members-projection-status-scope_grants-dim-region');
    expect(within(region).getByText('Regio')).toBeInTheDocument();
    const team = screen.getByTestId('members-projection-status-scope_grants-dim-team');
    expect(within(team).getByText('Ploeg')).toBeInTheDocument();
  });

  it('falls back to a READABLE form of the key when the entry carries no label', () => {
    const unlabelled: ProjectionStatus = {
      record_classes: {
        scope_grants: {
          expected: 1,
          delivered: 1,
          missing: 0,
          stale: 0,
          orphaned: 0,
          in_sync: true,
          version_max: null,
          dimensions: { region: { expected: 1, delivered: 1 } },
        },
      },
    };
    render(<MembersProjectionStatus status={unlabelled} lang="nl" />);
    const region = screen.getByTestId('members-projection-status-scope_grants-dim-region');
    // Never the bare storage token — a capitalised, de-underscored word.
    expect(within(region).getByText('Region')).toBeInTheDocument();
    expect(within(region).queryByText('region')).not.toBeInTheDocument();
  });

  it('humanises a snake_case key rather than showing underscores', () => {
    const snake: ProjectionStatus = {
      record_classes: {
        scope_grants: {
          expected: 1,
          delivered: 1,
          missing: 0,
          stale: 0,
          orphaned: 0,
          in_sync: true,
          version_max: null,
          dimensions: { aantal_kamers: { expected: 1, delivered: 1 } },
        },
      },
    };
    render(<MembersProjectionStatus status={snake} lang="nl" />);
    const row = screen.getByTestId(
      'members-projection-status-scope_grants-dim-aantal_kamers',
    );
    expect(within(row).getByText('Aantal kamers')).toBeInTheDocument();
  });

  it('falls back active-locale → en → key for a half-translated label', () => {
    const halfTranslated: ProjectionStatus = {
      record_classes: {
        scope_grants: {
          expected: 1,
          delivered: 1,
          missing: 0,
          stale: 0,
          orphaned: 0,
          in_sync: true,
          version_max: null,
          dimensions: { region: { label: { en: 'Region' }, expected: 1, delivered: 1 } },
        },
      },
    };
    // Dutch is the active locale, but only `en` is authored → the en label wins over the key.
    render(<MembersProjectionStatus status={halfTranslated} lang="nl" />);
    const region = screen.getByTestId('members-projection-status-scope_grants-dim-region');
    expect(within(region).getByText('Region')).toBeInTheDocument();
  });
});
});