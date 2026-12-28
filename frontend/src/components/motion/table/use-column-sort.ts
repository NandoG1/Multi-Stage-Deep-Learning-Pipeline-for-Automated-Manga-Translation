import { useCallback, useMemo } from "react";
import type { SortState, TableColumn, TableRow } from "./types";
import { readSortValue } from "./utils";

export function useColumnSort<T>({
  rows,
  columns,
  sort,
  onSortChange,
}: {
  rows: TableRow<T>[];
  columns: TableColumn<T>[];
  sort: SortState | null;
  onSortChange: (sort: SortState) => void;
}) {
  const toggleSort = useCallback(
    (key: string) => {
      const ascending = sort?.key === key && sort.direction === "asc";
      onSortChange({ key, direction: ascending ? "desc" : "asc" });
    },
    [sort, onSortChange],
  );

  const sortedRows = useMemo(() => {
    const column = columns.find((c) => c.key === sort?.key);
    if (!sort || !column) return rows;
    return [...rows].sort((a, b) => {
      const av = readSortValue(a.row, column);
      const bv = readSortValue(b.row, column);
      const cmp =
        typeof av === "number" && typeof bv === "number"
          ? av - bv
          : String(av).localeCompare(String(bv));
      return sort.direction === "asc" ? cmp : -cmp;
    });
  }, [rows, sort, columns]);

  return { sortedRows, toggleSort };
}
