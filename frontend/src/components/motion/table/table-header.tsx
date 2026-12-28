"use client";

import { ChevronUp } from "lucide-react";
import { motion } from "motion/react";
import { EASE_OUT } from "@/lib/ease";
import { cn } from "@/lib/utils";
import type { SortState, TableColumn } from "./types";
import { alignFlex, alignText } from "./utils";

export function TableHeader<T>({
  columns,
  headerHeight,
  reduce,
  sort,
  onToggleSort,
}: {
  columns: TableColumn<T>[];
  headerHeight: number;
  reduce: boolean;
  sort: SortState | null;
  onToggleSort: (key: string) => void;
}) {
  return (
    <thead>
      <tr style={{ height: headerHeight }}>
        {columns.map((column) => {
          const active = sort?.key === column.key;
          return (
            <th
              key={column.key}
              style={{ backgroundColor: "var(--color-muted)" }}
              aria-sort={
                active
                  ? sort.direction === "asc"
                    ? "ascending"
                    : "descending"
                  : undefined
              }
              className={cn(
                "sticky top-0 z-30 border-foreground border-b-2 bg-card p-0 font-semibold text-muted-foreground",
                active &&
                  "bg-card text-foreground shadow-[inset_0_-4px_0_var(--color-primary)]",
              )}
            >
              <div
                className={cn("flex h-full items-center", alignFlex(column.align))}
                style={{ height: headerHeight }}
              >
                {column.sortable ? (
                  <button
                    type="button"
                    onClick={() => onToggleSort(column.key)}
                    className={cn(
                      "flex h-full min-w-0 flex-1 select-none items-center gap-1 px-4 transition-colors hover:text-foreground",
                      alignFlex(column.align),
                    )}
                  >
                    <span className="truncate">{column.header}</span>
                    <motion.span
                      aria-hidden
                      className="inline-flex shrink-0"
                      animate={{
                        rotate: active && sort.direction === "desc" ? 180 : 0,
                        opacity: active ? 1 : 0.55,
                      }}
                      transition={
                        reduce
                          ? { duration: 0 }
                          : { duration: 0.18, ease: EASE_OUT }
                      }
                    >
                      <ChevronUp className="h-3.5 w-3.5" />
                    </motion.span>
                  </button>
                ) : (
                  <span
                    className={cn(
                      "min-w-0 flex-1 truncate px-4",
                      alignText(column.align),
                    )}
                  >
                    {column.header}
                  </span>
                )}
              </div>
            </th>
          );
        })}
      </tr>
    </thead>
  );
}
