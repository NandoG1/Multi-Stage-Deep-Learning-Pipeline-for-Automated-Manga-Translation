"use client";

import { useVirtualizer } from "@tanstack/react-virtual";
import { useReducedMotion } from "motion/react";
import { useMemo, useRef } from "react";
import { cn } from "@/lib/utils";
import { SkeletonRows } from "./skeleton-rows";
import { TableHeader } from "./table-header";
import type { TableProps } from "./types";
import { useColumnSort } from "./use-column-sort";
import { alignText } from "./utils";

export type { SortState, TableColumn } from "./types";

export function Table<T>({
  data,
  columns,
  getRowId,
  sort,
  onSortChange,
  minColumnWidth = 64,
  rowHeight = 48,
  headerHeight = 48,
  height = 440,
  loading = false,
  onRowClick,
  skeletonRows = 3,
  emptyState,
  className,
}: TableProps<T>) {
  const reduce = useReducedMotion();
  const scrollRef = useRef<HTMLDivElement>(null);

  const rows = useMemo(
    () => data.map((row) => ({ row, id: getRowId(row) })),
    [data, getRowId],
  );
  const { sortedRows, toggleSort } = useColumnSort({
    rows,
    columns,
    sort,
    onSortChange,
  });

  const virtualizer = useVirtualizer({
    count: sortedRows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => rowHeight,
    overscan: 10,
  });
  const virtualItems = virtualizer.getVirtualItems();
  const paddingTop = virtualItems[0]?.start ?? 0;
  const paddingBottom = virtualItems.length
    ? virtualizer.getTotalSize() - virtualItems[virtualItems.length - 1].end
    : 0;

  // A fixed-layout table squeezes its columns instead of scrolling, so it needs a minimum width.
  const minTableWidth = columns.reduce(
    (sum, column) => sum + (column.width ? Number.parseFloat(column.width) : minColumnWidth),
    0,
  );

  return (
    <div
      className={cn(
        "w-full overflow-hidden border border-border bg-card text-sm",
        className,
      )}
    >
      <div ref={scrollRef} className="overflow-auto" style={{ height }}>
        <table
          className="border-separate border-spacing-0"
          style={{
            tableLayout: "fixed",
            width: "100%",
            minWidth: `max(100%, ${Math.round(minTableWidth)}px)`,
          }}
        >
          <colgroup>
            {columns.map((column) => (
              <col
                key={column.key}
                style={column.width ? { width: column.width } : undefined}
              />
            ))}
          </colgroup>

          <TableHeader
            columns={columns}
            headerHeight={headerHeight}
            reduce={!!reduce}
            sort={sort}
            onToggleSort={toggleSort}
          />

          <tbody>
            {sortedRows.length === 0 ? (
              loading ? (
                <SkeletonRows
                  count={Math.max(1, Math.ceil(height / rowHeight))}
                  columns={columns}
                  rowHeight={rowHeight}
                />
              ) : (
                <tr>
                  <td
                    colSpan={columns.length}
                    className="p-10 text-center text-muted-foreground"
                  >
                    {emptyState}
                  </td>
                </tr>
              )
            ) : (
              <>
                {paddingTop > 0 ? (
                  <tr aria-hidden style={{ height: paddingTop }}>
                    <td colSpan={columns.length} />
                  </tr>
                ) : null}
                {virtualItems.map((item) => {
                  const { row, id } = sortedRows[item.index];
                  return (
                    <tr
                      key={id}
                      style={{ height: rowHeight }}
                      tabIndex={0}
                      onClick={(event) => {
                        const target = event.target;
                        if (
                          target instanceof Element &&
                          target.closest("button, a, input, select, textarea, [role='button'], [role='combobox']")
                        ) return;
                        onRowClick(row);
                      }}
                      onKeyDown={(event) => {
                        if (
                          event.target === event.currentTarget &&
                          (event.key === "Enter" || event.key === " ")
                        ) {
                          event.preventDefault();
                          onRowClick(row);
                        }
                      }}
                      className="group cursor-pointer border-border border-b hover:bg-muted"
                    >
                      {columns.map((column) => (
                        <td
                          key={column.key}
                          className={cn(
                            "relative z-0 truncate bg-card px-4 text-foreground group-hover:bg-muted",
                            alignText(column.align),
                          )}
                        >
                          {column.cell(row)}
                        </td>
                      ))}
                    </tr>
                  );
                })}
                {paddingBottom > 0 ? (
                  <tr aria-hidden style={{ height: paddingBottom }}>
                    <td colSpan={columns.length} />
                  </tr>
                ) : null}
                {loading ? (
                  <SkeletonRows
                    count={skeletonRows}
                    columns={columns}
                    rowHeight={rowHeight}
                  />
                ) : null}
              </>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
