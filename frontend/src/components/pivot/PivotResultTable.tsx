/**
 * PivotResultTable Component — Flat & Hierarchical Modes
 *
 * Renders pivot query results in a flat table layout or a hierarchical
 * tree layout using Chakra UI Table with FilterableHeader for sorting.
 * Displays group columns as row identifiers and aggregate columns as
 * formatted numeric values.
 *
 * Hierarchical mode uses buildHierarchicalTree() to construct a nested
 * tree from flat GROUP BY + WITH ROLLUP results. The first group column
 * defines top-level nodes; subsequent columns create nested children.
 * Parent rows show rolled-up aggregates and support expand/collapse.
 *
 * Supports loading state, empty state, and a three-way number format toggle
 * (decimal / whole / k-notation) applied to all aggregate measure columns.
 *
 * Requirements: 3.4, 3.5, 3.6, 3.7, 3.8, 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7
 * Reference: .kiro/specs/dynamic-pivot-views/design.md §5 PivotResultTable
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  AlertIcon,
  Box,
  Button,
  ButtonGroup,
  Card,
  CardBody,
  Checkbox,
  Flex,
  Icon,
  Spinner,
  Table,
  TableContainer,
  Tbody,
  Td,
  Text,
  Th,
  Thead,
  Tr,
} from '@chakra-ui/react';
import { ChevronDownIcon, ChevronRightIcon } from '@chakra-ui/icons';
import { useTypedTranslation } from '../../hooks/useTypedTranslation';
import { useFilterableTable } from '../../hooks/useFilterableTable';
import { FilterableHeader } from '../filters/FilterableHeader';
import { formatPivotNumber, resolveLocale } from '../../utils/pivotFormatting';
import {
  buildHierarchicalTree,
  flattenTree,
} from '../../utils/pivotTreeBuilder';
import type { PivotTreeNode } from '../../utils/pivotTreeBuilder';
import type {
  NumberFormat,
  PivotColumnMeta,
  PivotConfig,
} from '../../types/pivot';
import { PivotResultTablePivoted, isPivotedResult } from './PivotResultTablePivoted';
import { PivotExportMenu } from './PivotExportMenu';

// ---------------------------------------------------------------------------
// Props
// ---------------------------------------------------------------------------

export interface PivotResultTableProps {
  /** Result rows from the pivot query */
  data: Record<string, any>[];
  /** Column metadata describing each column in the result */
  columns: PivotColumnMeta[];
  /** The pivot configuration that produced these results */
  config: PivotConfig;
  /** Whether a query is currently executing */
  isLoading: boolean;
  /** Override number format externally (when omitted, the internal toggle controls it) */
  numberFormat?: NumberFormat;
  /** Callback when the user changes the number format via the toggle */
  onNumberFormatChange?: (format: NumberFormat) => void;
  /**
   * Suppress the table's built-in `PivotExportMenu` (findings F-008). The menu's
   * "Export underlying data" option calls the Flask SQL `exportUnderlying` path,
   * which only works for the server-side SQL engine — it fails for the
   * client-side Member Analytics adapter (`data_source: 'members'`). A consumer
   * that provides its OWN output actions (Member Analytics: one CSV / PDF-labels
   * / mail group in the capability-gated `pivot-result-actions` slot) sets this
   * so there is a SINGLE action group, not a duplicate + a broken underlying
   * export. Defaults to `false` — FIN/STR keep the framework's built-in menu.
   */
  hideExportMenu?: boolean;
  /**
   * Called whenever the table's VISIBLE rows change — i.e. the rows after the
   * user's in-table column filters + sort are applied (flat mode's
   * `processedData`). A consumer that owns its OWN export actions (Member
   * Analytics: the CSV / PDF-labels / mail group in the capability-gated
   * `pivot-result-actions` slot) uses this so an export reflects exactly the
   * filtered subset the user SEES, not the full unfiltered result (findings:
   * "table filters do not limit the export"). Fires on mount and on every
   * filter/sort change. Only wired for flat mode (the mode member analytics
   * uses); hierarchical/pivoted modes manage their own derived rows.
   */
  onVisibleRowsChange?: (rows: Record<string, any>[]) => void;
  /**
   * Opt-in row SELECTION (default off). When `selectable`, the flat table renders a leading
   * checkbox column (header = select-all); the SELECTED visible rows are reported via
   * `onSelectionChange` (Member Analytics mails only the picked rows). Absent → no checkbox
   * column, so every existing pivot (FIN/STR) renders byte-identically.
   */
  selectable?: boolean;
  onSelectionChange?: (rows: Record<string, unknown>[]) => void;
  /**
   * Optional display-label map for result columns, keyed by a column's raw
   * `name` (findings: "result column headers stay English"). The pivot result's
   * `columns[].name` is the raw field key (`membership_type`, `clubblad`) or an
   * aggregate expression (`COUNT(*)`, `SUM(age)`); the SQL framework renders that
   * verbatim, so a Dutch tenant sees English keys even though `fieldConfig` has
   * Dutch labels. When provided, a header renders `columnLabels[col.name]`
   * (falling back to `col.name` when a column is not mapped), so the consumer
   * (Member Analytics) can localize headers from its field config without
   * changing the SQL callers (FIN/STR omit this prop → unchanged DB-key
   * behavior). The underlying result data + export keys are unaffected — this is
   * purely a header display concern.
   */
  columnLabels?: Record<string, string>;
}

/** The three available number format options for the toggle. */
const NUMBER_FORMAT_OPTIONS: NumberFormat[] = ['decimal', 'whole', 'k-notation'];

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/**
 * Determine the default number format for an aggregate column based on its
 * data type and aggregation function. COUNT always uses whole numbers;
 * decimal/currency types use 2dp; integers use whole.
 */
function getDefaultFormat(col: PivotColumnMeta): NumberFormat {
  if (col.function === 'COUNT') return 'whole';
  if (col.dataType === 'decimal' || col.dataType === 'float' || col.dataType === 'double') {
    return 'decimal';
  }
  return 'whole';
}

/**
 * Format a cell value for display. Group columns are returned as-is;
 * aggregate columns are formatted using the pivot number formatter.
 *
 * When `activeFormat` is set (from the toggle), it overrides the per-column
 * default for all aggregate columns. When null, each column uses its own
 * default based on data type and aggregation function.
 */
function formatCellValue(
  value: any,
  col: PivotColumnMeta,
  activeFormat: NumberFormat | null,
  locale: string,
): string {
  if (value == null) return '';

  // Group columns: display raw value
  if (col.type === 'group') {
    return String(value);
  }

  // Aggregate columns: apply number formatting
  const numValue = typeof value === 'number' ? value : Number(value);
  if (Number.isNaN(numValue)) return String(value);

  const format = activeFormat ?? getDefaultFormat(col);
  return formatPivotNumber(numValue, format, locale);
}

/**
 * Build the initial filter state from column metadata.
 * Every column gets an empty string filter value.
 */
function buildInitialFilters(columns: PivotColumnMeta[]): Record<string, string> {
  const filters: Record<string, string> = {};
  for (const col of columns) {
    filters[col.name] = '';
  }
  return filters;
}

// ---------------------------------------------------------------------------
// Hierarchical mode helpers
// ---------------------------------------------------------------------------

/** Indentation per depth level in pixels. */
const INDENT_PX = 24;

/**
 * Build the aggregate function map from column metadata.
 * Maps aggregate column names to their aggregation function for rollup computation.
 */
function buildAggregateFunctionMap(
  columns: PivotColumnMeta[],
): Record<string, 'SUM' | 'COUNT' | 'AVG' | 'MIN' | 'MAX'> {
  const map: Record<string, 'SUM' | 'COUNT' | 'AVG' | 'MIN' | 'MAX'> = {};
  for (const col of columns) {
    if (col.type === 'aggregate' && col.function) {
      map[col.name] = col.function;
    }
  }
  return map;
}

/**
 * Determine whether hierarchical mode should be active.
 * Requires: displayMode === 'hierarchical' AND 2+ group columns.
 */
function shouldUseHierarchical(config: PivotConfig): boolean {
  return config.displayMode === 'hierarchical' && config.groupColumns.length >= 2;
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export function PivotResultTable({
  data,
  columns,
  config,
  isLoading,
  numberFormat,
  onNumberFormatChange,
  hideExportMenu = false,
  onVisibleRowsChange,
  columnLabels,
  selectable = false,
  onSelectionChange,
}: PivotResultTableProps): React.ReactElement {
  const { t, i18n } = useTypedTranslation('reports');
  const locale = resolveLocale(i18n.language);

  // Resolve a column's HEADER label: the consumer-supplied `columnLabels` map
  // (keyed by the raw column name) when present, else the raw name verbatim.
  // Purely a display concern — the result data + export keys stay the raw name,
  // and a SQL caller (FIN/STR) that omits the prop renders the DB key unchanged.
  const labelForColumn = useCallback(
    (name: string): string => columnLabels?.[name] ?? name,
    [columnLabels],
  );

  // Internal number format state — controlled externally when numberFormat prop is set
  const [internalFormat, setInternalFormat] = useState<NumberFormat>('decimal');
  const [selectedRowIndexes, setSelectedRowIndexes] = useState<Set<number>>(
    () => new Set(),
  );
  const activeFormat = numberFormat ?? internalFormat;

  const handleFormatChange = (fmt: NumberFormat) => {
    setInternalFormat(fmt);
    onNumberFormatChange?.(fmt);
  };

  // Check if there are any aggregate columns (toggle only makes sense when there are)
  const hasAggregateColumns = columns.some((col) => col.type === 'aggregate');

  // Determine if hierarchical mode is active
  const isHierarchical = shouldUseHierarchical(config);

  // Determine if column-pivoted mode is active
  const isPivoted = isPivotedResult(columns);

  // -----------------------------------------------------------------------
  // Hierarchical tree state
  // -----------------------------------------------------------------------
  const groupColumnNames = useMemo(
    () => columns.filter((c) => c.type === 'group').map((c) => c.name),
    [columns],
  );
  const aggregateColumnNames = useMemo(
    () => columns.filter((c) => c.type === 'aggregate').map((c) => c.name),
    [columns],
  );
  const aggregateFunctionMap = useMemo(
    () => buildAggregateFunctionMap(columns),
    [columns],
  );

  // Build tree from flat data (only when hierarchical mode is active)
  const [treeNodes, setTreeNodes] = useState<PivotTreeNode[]>([]);

  // Rebuild tree when data or config changes
  useEffect(() => {
    if (isHierarchical && data.length > 0 && groupColumnNames.length >= 2) {
      const tree = buildHierarchicalTree(data, groupColumnNames, aggregateColumnNames, {
        aggregateFunctions: aggregateFunctionMap,
      });
      setTreeNodes(tree);
    } else {
      setTreeNodes([]);
    }

  }, [data, isHierarchical, groupColumnNames, aggregateColumnNames, aggregateFunctionMap]);

  // Flatten tree for rendering (respects expand/collapse state)
  const flatNodes = useMemo(() => flattenTree(treeNodes), [treeNodes]);

  // Toggle expand/collapse for a node
  const toggleNode = useCallback(
    (targetNode: PivotTreeNode) => {
      // Deep-clone tree and toggle the matching node
      const toggleInTree = (nodes: PivotTreeNode[]): PivotTreeNode[] =>
        nodes.map((node) => {
          if (node === targetNode) {
            return { ...node, isExpanded: !node.isExpanded, children: node.children };
          }
          if (node.children.length > 0) {
            return { ...node, children: toggleInTree(node.children) };
          }
          return node;
        });
      setTreeNodes((prev) => toggleInTree(prev));
    },
    [],
  );

  // Expand all / collapse all
  const setAllExpanded = useCallback(
    (expanded: boolean) => {
      const setExpanded = (nodes: PivotTreeNode[]): PivotTreeNode[] =>
        nodes.map((node) => ({
          ...node,
          isExpanded: node.children.length > 0 ? expanded : node.isExpanded,
          children: setExpanded(node.children),
        }));
      setTreeNodes((prev) => setExpanded(prev));
    },
    [],
  );

  // -----------------------------------------------------------------------
  // Flat mode: filterable table
  // -----------------------------------------------------------------------
  const initialFilters = useMemo(() => buildInitialFilters(columns), [columns]);

  const {
    filters,
    setFilter,
    handleSort,
    sortField,
    sortDirection,
    processedData,
  } = useFilterableTable<Record<string, any>>(data, {
    initialFilters,
  });

  // Report the VISIBLE (post-filter/sort) rows to a consumer that owns its own
  // export (Member Analytics) so an export reflects the filtered subset the user
  // sees, not the full result (findings: "table filters do not limit the
  // export"). Flat mode only — the mode member analytics uses; the hook's
  // `processedData` is the authoritative filtered+sorted row set.
  useEffect(() => {
    if (!onVisibleRowsChange) return;
    if (isPivoted || isHierarchical) return;
    onVisibleRowsChange(processedData);
  }, [onVisibleRowsChange, processedData, isPivoted, isHierarchical]);

  const columnSortDirection = (field: string): 'asc' | 'desc' | null => {
    return sortField === field ? sortDirection : null;
  };

  // -----------------------------------------------------------------------
  // Shared toolbar (only rendered when we have data)
  // -----------------------------------------------------------------------
  const hasData = columns.length > 0 && data.length > 0;

  const rowCount = isPivoted
    ? data.length
    : isHierarchical
      ? flatNodes.length
      : processedData.length;

  const toolbar = hasData ? (
    <Flex justify="space-between" align="center" mb={2} wrap="wrap" gap={2}>
      <Flex align="center" gap={3}>
        <Text color="gray.400" fontSize="xs">
          {t('pivot.results.rowCount', { count: rowCount })}
        </Text>

        {/* Expand/Collapse all — only in hierarchical mode without column pivot */}
        {isHierarchical && !isPivoted && (
          <ButtonGroup size="xs" isAttached variant="outline">
            <Button
              onClick={() => setAllExpanded(true)}
              color="white"
              data-testid="expand-all"
            >
              {t('pivot.results.expandAll')}
            </Button>
            <Button
              onClick={() => setAllExpanded(false)}
              color="white"
              data-testid="collapse-all"
            >
              {t('pivot.results.collapseAll')}
            </Button>
          </ButtonGroup>
        )}

        {/* CSV export menu — suppressed when the consumer owns its own output
            actions (findings F-008: Member Analytics provides a single
            CSV/PDF-labels/mail group and must not also show the framework's
            two-option menu with the broken "Export underlying data"). */}
        {!hideExportMenu && (
          <PivotExportMenu
            data={data}
            columns={columns}
            config={config}
            numberFormat={activeFormat}
          />
        )}
      </Flex>

      {/* Number format toggle — only shown when aggregate columns exist */}
      {hasAggregateColumns && (
        <Flex align="center" gap={2}>
          <Text color="gray.400" fontSize="xs">
            {t('pivot.numberFormat.label')}
          </Text>
          <ButtonGroup size="xs" isAttached variant="outline">
            {NUMBER_FORMAT_OPTIONS.map((fmt) => (
              <Button
                key={fmt}
                colorScheme={activeFormat === fmt ? 'orange' : 'gray'}
                variant={activeFormat === fmt ? 'solid' : 'outline'}
                onClick={() => handleFormatChange(fmt)}
                color="white"
                data-testid={`number-format-${fmt}`}
              >
                {t(`pivot.numberFormat.${fmt === 'k-notation' ? 'kNotation' : fmt}`)}
              </Button>
            ))}
          </ButtonGroup>
        </Flex>
      )}
    </Flex>
  ) : null;

  // -----------------------------------------------------------------------
  // Render — single root element with conditional content inside.
  // This avoids the React removeChild error caused by switching between
  // completely different root elements (fragment vs Card) across renders.
  // -----------------------------------------------------------------------

  // No columns means no query has been executed yet — render nothing
  if (columns.length === 0 && !isLoading) {
    return <Box />;
  }

  // Optional row SELECTION handlers (default off — existing pivots are unaffected). Selection is
  // by the current VISIBLE row index (`processedData`) and reported to `onSelectionChange`.
  const toggleRow = (rowIndex: number) => {
    const next = new Set(selectedRowIndexes);
    if (next.has(rowIndex)) {
      next.delete(rowIndex);
    } else {
      next.add(rowIndex);
    }
    setSelectedRowIndexes(next);
    onSelectionChange?.(processedData.filter((_, i) => next.has(i)));
  };
  const toggleAll = () => {
    const allSelected =
      processedData.length > 0 && selectedRowIndexes.size === processedData.length;
    const next = new Set<number>();
    if (!allSelected) {
      for (let i = 0; i < processedData.length; i += 1) {
        next.add(i);
      }
    }
    setSelectedRowIndexes(next);
    onSelectionChange?.(processedData.filter((_, i) => next.has(i)));
  };

  return (
    <Card bg="gray.700">
      <CardBody>
        {/* Loading state */}
        {isLoading && (
          <Flex align="center" justify="center" py={8} gap={3}>
            <Spinner size="md" color="orange.400" />
            <Text color="gray.300" fontSize="sm">
              {t('pivot.results.loading')}
            </Text>
          </Flex>
        )}

        {/* Empty results — query executed but returned zero rows */}
        {!isLoading && columns.length > 0 && data.length === 0 && (
          <Alert status="info" borderRadius="md" bg="gray.600">
            <AlertIcon />
            <Text color="white" fontSize="sm">
              {t('pivot.results.noData')}
            </Text>
          </Alert>
        )}

        {/* Data content — only rendered when we have results */}
        {!isLoading && hasData && (
          <>
            {toolbar}

            {/* Column-pivoted mode */}
            {isPivoted && (
              <PivotResultTablePivoted
                data={data}
                columns={columns}
                config={config}
                numberFormat={activeFormat}
              />
            )}

            {/* Hierarchical mode */}
            {!isPivoted && isHierarchical && (
              <TableContainer overflowX="auto">
                <Table size="sm" variant="simple" w="auto">
                  <Thead>
                    <Tr>
                      {/* Single "Group" header for the tree label column */}
                      <Th color="gray.300" fontSize="xs" borderColor="gray.600">
                        {groupColumnNames.map(labelForColumn).join(' → ')}
                      </Th>
                      {/* Aggregate column headers */}
                      {columns
                        .filter((c) => c.type === 'aggregate')
                        .map((col) => (
                          <Th
                            key={col.name}
                            color="gray.300"
                            fontSize="xs"
                            borderColor="gray.600"
                            isNumeric
                          >
                            {labelForColumn(col.name)}
                          </Th>
                        ))}
                    </Tr>
                  </Thead>
                  <Tbody>
                    {flatNodes.map((node, idx) => {
                      const hasChildren = node.children.length > 0;
                      const isParent = hasChildren;

                      // Depth-based styling: higher levels are bolder with distinct backgrounds
                      const depthBg = node.depth === 0
                        ? 'gray.600'
                        : node.depth === 1
                          ? 'gray.650'
                          : undefined;
                      const depthFontWeight = node.depth === 0
                        ? 'bold'
                        : isParent
                          ? 'semibold'
                          : 'normal';
                      const depthFontSize = node.depth === 0
                        ? 'sm'
                        : node.depth === 1
                          ? 'sm'
                          : 'xs';
                      const depthBorderTop = node.depth === 0
                        ? '2px solid'
                        : node.depth === 1
                          ? '1px solid'
                          : undefined;
                      const depthBorderColor = node.depth === 0
                        ? 'orange.500'
                        : node.depth === 1
                          ? 'gray.500'
                          : undefined;

                      return (
                        <Tr
                          key={`${node.groupColumn}-${node.value}-${idx}`}
                          _hover={{ bg: 'gray.550' }}
                          cursor={isParent ? 'pointer' : 'default'}
                          onClick={isParent ? () => toggleNode(node) : undefined}
                          fontWeight={depthFontWeight}
                          bg={depthBg}
                          borderTop={depthBorderTop}
                          borderColor={depthBorderColor}
                          data-testid={`tree-row-${node.depth}-${node.value}`}
                        >
                          {/* Tree label cell with indentation and expand/collapse icon */}
                          <Td color="white" fontSize={depthFontSize}>
                            <Flex align="center">
                              <Box w={`${node.depth * INDENT_PX}px`} flexShrink={0} />
                              {isParent ? (
                                <Icon
                                  as={node.isExpanded ? ChevronDownIcon : ChevronRightIcon}
                                  boxSize={4}
                                  color="orange.400"
                                  mr={1}
                                  data-testid={`tree-toggle-${node.value}`}
                                />
                              ) : (
                                <Box w="20px" flexShrink={0} />
                              )}
                              <Text as="span" color={node.depth === 0 ? 'orange.300' : isParent ? 'orange.200' : 'white'}>
                                {node.value != null ? String(node.value) : t('pivot.results.grandTotal')}
                              </Text>
                            </Flex>
                          </Td>

                          {/* Aggregate value cells */}
                          {aggregateColumnNames.map((colName) => {
                            const col = columns.find((c) => c.name === colName);
                            const value = node.aggregates[colName];
                            return (
                              <Td
                                key={colName}
                                color="white"
                                fontSize={depthFontSize}
                                isNumeric
                              >
                                {col && value != null
                                  ? formatCellValue(value, col, activeFormat, locale)
                                  : ''}
                              </Td>
                            );
                          })}
                        </Tr>
                      );
                    })}
                  </Tbody>
                </Table>
              </TableContainer>
            )}

            {/* Flat mode */}
            {!isPivoted && !isHierarchical && (
              <TableContainer overflowX="auto">
                <Table size="sm" variant="simple" w="auto">
                  <Thead>
                    <Tr>
                      {selectable && (
                        <Th color="gray.300" fontSize="xs" borderColor="gray.600">
                          <Checkbox
                            data-testid="pivot-select-all"
                            isChecked={
                              processedData.length > 0 &&
                              selectedRowIndexes.size === processedData.length
                            }
                            onChange={toggleAll}
                          />
                        </Th>
                      )}
                      {columns.map((col) => (
                        <FilterableHeader
                          key={col.name}
                          label={labelForColumn(col.name)}
                          filterValue={filters[col.name]}
                          onFilterChange={(v) => setFilter(col.name, v)}
                          sortable
                          sortDirection={columnSortDirection(col.name)}
                          onSort={() => handleSort(col.name)}
                          isNumeric={col.type === 'aggregate'}
                        />
                      ))}
                    </Tr>
                  </Thead>
                  <Tbody>
                    {processedData.map((row, rowIndex) => (
                      <Tr
                        key={rowIndex}
                        _hover={{ bg: 'gray.600' }}
                      >
                        {selectable && (
                          <Td color="white" fontSize="sm">
                            <Checkbox
                              data-testid={`pivot-select-row-${rowIndex}`}
                              isChecked={selectedRowIndexes.has(rowIndex)}
                              onChange={() => toggleRow(rowIndex)}
                            />
                          </Td>
                        )}
                        {columns.map((col) => (
                          <Td
                            key={col.name}
                            color="white"
                            fontSize="sm"
                            isNumeric={col.type === 'aggregate'}
                          >
                            {formatCellValue(row[col.name], col, activeFormat, locale)}
                          </Td>
                        ))}
                      </Tr>
                    ))}
                  </Tbody>
                </Table>
              </TableContainer>
            )}
          </>
        )}
      </CardBody>
    </Card>
  );
}

export default PivotResultTable;
