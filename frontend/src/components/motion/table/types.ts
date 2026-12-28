import type { ReactNode } from "react";

export type SortDirection = "asc" | "desc";

export type SortState = {
  key: string;
  direction: SortDirection;
};

export type TableColumn<T> = {
  key: string;
  header: ReactNode;
  sortable?: boolean;
  align?: "left" | "center" | "right";
  width?: `${number}px`;
  cell: (row: T) => ReactNode;
  sortValue?: (row: T) => string | number;
};

export interface TableProps<T> {
  data: T[];
  columns: TableColumn<T>[];
  getRowId: (row: T) => string;
  sort: SortState | null;
  onSortChange: (sort: SortState) => void;
  minColumnWidth?: number;
  rowHeight?: number;
  headerHeight?: number;
  height?: number;
  loading?: boolean;
  onRowClick: (row: T) => void;
  skeletonRows?: number;
  emptyState: ReactNode;
  className?: string;
}

export type TableRow<T> = { row: T; id: string };
