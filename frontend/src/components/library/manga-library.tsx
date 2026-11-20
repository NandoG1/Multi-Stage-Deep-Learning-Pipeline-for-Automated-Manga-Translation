"use client";

import Image from "next/image";
import Link from "next/link";
import {
  BookOpen,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Grid2X2,
  Info,
  List,
  LoaderCircle,
  MoreHorizontal,
  Play,
  Pencil,
  Search,
  Trash2,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent,
  type ReactNode,
} from "react";
import { AttachmentUpload, type AttachmentUploadItem } from "@/components/motion/attachment-upload";
import {
  MorphPopover,
  MorphPopoverContent,
  MorphPopoverTrigger,
} from "@/components/motion/popover-morph";
import {
  CenterMorphModal,
  CenterMorphModalContent,
} from "@/components/motion/center-morph-modal";
import { Tabs, TabsList, TabsTrigger } from "@/components/motion/tabs";
import { Table, type SortState, type TableColumn } from "@/components/motion/table";
import { MangaReader } from "@/components/library/manga-reader";
import { OptionList, SelectField } from "@/components/select-field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useCopy } from "@/components/language-provider";
import { apiBlobRequest, apiRequest } from "@/lib/api";
import { useMediaQuery } from "@/lib/hooks/use-media-query";
import {
  localizeError,
  type Copy,
  type Language,
  type MangaStatus,
} from "@/lib/translate-copy";
import { cn } from "@/lib/utils";

type Manga = {
  id: number;
  title: string;
  status: MangaStatus;
  page_count: number | null;
  file_size_bytes: number;
  created_date: string | null;
  last_updated_date: string | null;
  last_read_page: number;
  has_started_reading: boolean;
  cover_image?: string;
};

type Pagination = {
  total_items: number;
  total_pages: number;
  current_page: number;
  per_page: number;
  has_next: boolean;
  has_prev: boolean;
};

type MangaListResponse = { mangas: Manga[]; pagination: Pagination };
type ViewMode = "cards" | "table";
type Labels = Copy["library"];
type StatusLabels = Copy["status"];
export type SortField = "title" | "created_date" | "page_count";
export type SortOrder = "asc" | "desc";

const STATUS_OPTIONS: MangaStatus[] = [
  "Reading",
  "On-Hold",
  "Dropped",
  "Plan to Read",
  "Completed",
];

const SORT_FIELDS: SortField[] = ["title", "created_date", "page_count"];
const DEFAULT_SORT_BY: SortField = "title";
const DEFAULT_SORT_ORDER: SortOrder = "asc";
const PER_PAGE_OPTIONS = [5, 10, 20, 50];
const PROGRESS_SAVE_DELAY = 500;
// Phones get a stacked list instead of the table; tablets get a narrower table.
const COMPACT_TABLE_QUERY = "(max-width: 767px)";
const MEDIUM_TABLE_QUERY = "(max-width: 1023px)";

const STATUS_STYLES: Record<MangaStatus, string> = {
  "Reading": "bg-sky-200 text-sky-950 dark:bg-sky-700 dark:text-white",
  "Plan to Read": "bg-purple-200 text-purple-950 dark:bg-purple-700 dark:text-white",
  "Completed": "bg-emerald-200 text-emerald-950 dark:bg-emerald-700 dark:text-white",
  "On-Hold": "bg-amber-200 text-amber-950 dark:bg-amber-700 dark:text-white",
  "Dropped": "bg-rose-200 text-rose-950 dark:bg-rose-700 dark:text-white",
};

/**
 * One width for every status tag in the list views, wide enough for the
 * longest label in either language, so the tags line up down the column.
 */
const STATUS_TAG_WIDTH = "w-36 max-w-full justify-between";

const MENU_ITEM =
  "flex min-h-10 w-full items-center gap-2 px-3 text-left text-sm font-medium outline-none transition-colors hover:bg-foreground hover:text-background focus-visible:bg-foreground focus-visible:text-background";

function isSortField(value: string): value is SortField {
  return (SORT_FIELDS as string[]).includes(value);
}

function isStatus(value: string): value is MangaStatus {
  return (STATUS_OPTIONS as string[]).includes(value);
}

function StatusBadge({ status, labels }: { status: MangaStatus; labels: StatusLabels }) {
  return (
    <span className={cn("inline-flex w-fit items-center border border-foreground px-2 py-1 text-xs font-bold", STATUS_STYLES[status])}>
      {labels[status]}
    </span>
  );
}

function Isolate({ children }: { children: ReactNode }) {
  return (
    <div className="contents" onClick={(event: MouseEvent) => event.stopPropagation()}>
      {children}
    </div>
  );
}

/** The status tag doubles as the control that changes it. */
function StatusPicker({
  status,
  labels,
  ariaLabel,
  onChange,
  className,
  rootClassName,
}: {
  status: MangaStatus;
  labels: StatusLabels;
  ariaLabel: string;
  onChange: (status: MangaStatus) => void;
  className?: string;
  rootClassName?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <MorphPopover open={open} onOpenChange={setOpen} className={rootClassName}>
      <MorphPopoverTrigger>
        <button
          type="button"
          aria-label={ariaLabel}
          aria-haspopup="listbox"
          aria-expanded={open}
          className={cn(
            "flex h-8 min-w-0 items-center gap-1 whitespace-nowrap border border-foreground pl-2 pr-1.5 text-xs font-bold outline-none focus-visible:ring-2 focus-visible:ring-ring",
            STATUS_STYLES[status],
            className,
          )}
        >
          <span className="truncate">{labels[status]}</span>
          <ChevronDown className={cn("size-3 shrink-0 transition-transform duration-200", open && "rotate-180")} />
        </button>
      </MorphPopoverTrigger>
      <MorphPopoverContent side="bottom" align="start" sideOffset={4} className="w-48 p-0">
        <OptionList
          value={status}
          options={STATUS_OPTIONS.map((option) => ({ value: option, label: labels[option] }))}
          onSelect={(next) => {
            setOpen(false);
            if (isStatus(next)) onChange(next);
          }}
        />
      </MorphPopoverContent>
    </MorphPopover>
  );
}

function getReadProgress(manga: Manga, labels: Labels) {
  return manga.has_started_reading
    ? labels.progress(manga.last_read_page, manga.page_count)
    : labels.notStarted;
}

/** Just the numbers, for the narrow table column. */
function getReadCount(manga: Manga, labels: Labels) {
  return manga.has_started_reading
    ? `${manga.last_read_page} / ${manga.page_count ?? "?"}`
    : labels.notStarted;
}

function formatDate(date: string | null, language: Language) {
  if (!date) return "–";
  const parsed = new Date(date);
  if (Number.isNaN(parsed.getTime())) return "–";
  return new Intl.DateTimeFormat(language === "ID" ? "id-ID" : "en-US", {
    dateStyle: "medium",
  }).format(parsed);
}

function formatFileSize(bytes: number) {
  if (bytes <= 0) return "–";
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function CenterModal({
  title,
  onClose,
  children,
  className = "",
  showTitle = true,
  showCloseButton = true,
  containerClassName,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  className?: string;
  showTitle?: boolean;
  showCloseButton?: boolean;
  containerClassName?: string;
}) {
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);
  const handleOpenChange = useCallback((open: boolean) => {
    if (!open) onCloseRef.current();
  }, []);

  return (
    <CenterMorphModal open onOpenChange={handleOpenChange}>
      <CenterMorphModalContent
        ariaLabel={title}
        showCloseButton={showCloseButton}
        containerClassName={containerClassName}
        className={cn(
          "max-h-[calc(100dvh-2rem)] overflow-y-auto overscroll-contain p-5 sm:p-7",
          className,
        )}
      >
        {showTitle && title && (
          <h2 className="mb-5 pr-10 text-lg font-bold leading-snug">{title}</h2>
        )}
        {children}
      </CenterMorphModalContent>
    </CenterMorphModal>
  );
}

function MangaActions({
  manga,
  labels,
  onEdit,
  onDelete,
  onDetails,
  triggerClassName,
}: {
  manga: Manga;
  labels: Labels;
  onEdit: (manga: Manga) => void;
  onDelete: (manga: Manga) => void;
  onDetails?: (manga: Manga) => void;
  triggerClassName?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <MorphPopover open={open} onOpenChange={setOpen}>
      <MorphPopoverTrigger>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label={labels.actionsFor(manga.title)}
          className={triggerClassName}
        >
          <MoreHorizontal />
        </Button>
      </MorphPopoverTrigger>
      <MorphPopoverContent side="bottom" align="end" sideOffset={4} className="w-48 p-0">
        {onDetails && (
          <button
            type="button"
            className={MENU_ITEM}
            onClick={() => { setOpen(false); onDetails(manga); }}
          >
            <Info className="size-4" /> {labels.details}
          </button>
        )}
        <button
          type="button"
          className={MENU_ITEM}
          onClick={() => { setOpen(false); onEdit(manga); }}
        >
          <Pencil className="size-4" /> {labels.edit}
        </button>
        <button
          type="button"
          className={cn(MENU_ITEM, "text-destructive hover:bg-destructive focus-visible:bg-destructive")}
          onClick={() => { setOpen(false); onDelete(manga); }}
        >
          <Trash2 className="size-4" /> {labels.delete}
        </button>
      </MorphPopoverContent>
    </MorphPopover>
  );
}

function DetailRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-border py-2.5 last:border-b-0">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="min-w-0 truncate text-right text-sm font-semibold tabular-nums">{children}</dd>
    </div>
  );
}

/** Screentone stands in for a cover that has not been set. */
function CoverPlaceholder({ className, iconClassName }: { className?: string; iconClassName?: string }) {
  return (
    <span className={cn("tone grid place-items-center bg-muted", className)}>
      <BookOpen className={cn("text-muted-foreground", iconClassName)} />
    </span>
  );
}

/** The list view on phones: one stacked row per manga, no sideways scrolling. */
function MangaList({
  mangas,
  labels,
  statusLabels,
  loading,
  onOpen,
  onPreviewCover,
  onStatusChange,
  onEdit,
  onDelete,
  onDetails,
}: {
  mangas: Manga[];
  labels: Labels;
  statusLabels: StatusLabels;
  loading: boolean;
  onOpen: (manga: Manga) => void;
  onPreviewCover: (manga: Manga) => void;
  onStatusChange: (manga: Manga, status: MangaStatus) => void;
  onEdit: (manga: Manga) => void;
  onDelete: (manga: Manga) => void;
  onDetails: (manga: Manga) => void;
}) {
  return (
    <ul
      aria-busy={loading}
      className={cn("border-2 border-foreground bg-card transition-opacity", loading && "opacity-60")}
    >
      {mangas.map((manga) => {
        const openLabel = manga.has_started_reading ? labels.resume : labels.startReading;
        return (
          <li
            key={manga.id}
            className="flex items-center gap-3 border-b border-border p-3 last:border-b-0"
          >
            {manga.cover_image ? (
              <button
                type="button"
                aria-label={labels.coverPreview(manga.title)}
                onClick={() => onPreviewCover(manga)}
                className="h-[72px] w-12 shrink-0 cursor-zoom-in overflow-hidden border border-foreground bg-muted outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <Image src={manga.cover_image} alt="" width={96} height={144} unoptimized className="size-full object-cover" />
              </button>
            ) : (
              <CoverPlaceholder className="h-[72px] w-12 shrink-0 border border-foreground" iconClassName="size-5" />
            )}
            <div className="min-w-0 flex-1">
              <button
                type="button"
                onClick={() => onOpen(manga)}
                className="block w-full text-left outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <span className="line-clamp-2 text-sm font-semibold leading-snug" title={manga.title}>
                  {manga.title}
                </span>
              </button>
              <p className="mt-1 text-xs tabular-nums text-muted-foreground">
                {getReadProgress(manga, labels)}
              </p>
              <StatusPicker
                status={manga.status}
                labels={statusLabels}
                ariaLabel={labels.statusFor(manga.title)}
                onChange={(next) => onStatusChange(manga, next)}
                rootClassName="mt-2 min-w-0 max-w-full"
                className={STATUS_TAG_WIDTH}
              />
            </div>
            <div className="flex shrink-0 flex-col items-center gap-1">
              <Button
                type="button"
                size="icon-lg"
                aria-label={`${openLabel}: ${manga.title}`}
                title={openLabel}
                onClick={() => onOpen(manga)}
              >
                <Play className="size-3.5 fill-current" />
              </Button>
              <MangaActions
                manga={manga}
                labels={labels}
                onEdit={onEdit}
                onDelete={onDelete}
                onDetails={onDetails}
                triggerClassName="size-10"
              />
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function MangaLibrary({
  accessToken,
  language,
  initialSortBy = DEFAULT_SORT_BY,
  initialSortOrder = DEFAULT_SORT_ORDER,
}: {
  accessToken: string;
  language: Language;
  initialSortBy?: SortField;
  initialSortOrder?: SortOrder;
}) {
  const copy = useCopy();
  const text = copy.library;
  const statusLabels = copy.status;
  const authorization = useMemo(
    () => ({ Authorization: `Bearer ${accessToken}` }),
    [accessToken],
  );
  const [mangas, setMangas] = useState<Manga[]>([]);
  const [pagination, setPagination] = useState<Pagination | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [listRetry, setListRetry] = useState(0);
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(10);
  const [status, setStatus] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<SortField>(initialSortBy);
  const [order, setOrder] = useState<SortOrder>(initialSortOrder);
  const [view, setView] = useState<ViewMode>("cards");
  const [submitting, setSubmitting] = useState(false);
  const [editManga, setEditManga] = useState<Manga | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editStatus, setEditStatus] = useState<MangaStatus>("Plan to Read");
  const [editCoverFiles, setEditCoverFiles] = useState<AttachmentUploadItem[]>([]);
  const [deleteManga, setDeleteManga] = useState<Manga | null>(null);
  const [deleteConfirmation, setDeleteConfirmation] = useState("");
  const [detailsManga, setDetailsManga] = useState<Manga | null>(null);
  const [imagePreview, setImagePreview] = useState<Manga | null>(null);
  const [pdfManga, setPdfManga] = useState<Manga | null>(null);
  const [readerPage, setReaderPage] = useState(1);
  const progressTimerRef = useRef<number | undefined>(undefined);
  const pendingProgressRef = useRef<{ id: number; page: number } | null>(null);
  const pdfMangaId = pdfManga?.id ?? null;

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      setPage(1);
      setSearch(searchInput.trim());
    }, 250);
    return () => window.clearTimeout(timeout);
  }, [searchInput]);

  useEffect(() => {
    let cancelled = false;
    const params = new URLSearchParams({
      page: String(page),
      per_page: String(perPage),
      sort_by: sortBy,
      order,
    });
    if (status) params.set("status", status);
    if (search) params.set("search", search);

    const loadingTimer = window.setTimeout(() => {
      setLoading(true);
      setError("");
    }, 0);
    apiRequest<MangaListResponse>(`/kai/manga/list?${params}`, {
      headers: authorization,
    })
      .then((response) => {
        if (cancelled) return;
        setMangas(response.mangas);
        setPagination(response.pagination);
      })
      .catch((requestError: unknown) => {
        if (cancelled) return;
        setError(localizeError(requestError, language));
      })
      .finally(() => {
        window.clearTimeout(loadingTimer);
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
      window.clearTimeout(loadingTimer);
    };
  }, [authorization, page, perPage, status, search, sortBy, order, listRetry, language]);

  const flushProgress = useCallback(() => {
    if (progressTimerRef.current !== undefined) {
      window.clearTimeout(progressTimerRef.current);
      progressTimerRef.current = undefined;
    }
    const pending = pendingProgressRef.current;
    if (!pending) return;
    pendingProgressRef.current = null;
    void apiRequest(`/kai/manga/progress/${pending.id}`, {
      method: "PUT",
      headers: { ...authorization, "Content-Type": "application/json" },
      body: JSON.stringify({ last_read_page: pending.page }),
    }).catch((requestError: unknown) => {
      setError(localizeError(requestError, language));
    });
  }, [authorization, language]);

  const saveProgress = useCallback((id: number, pageNumber: number) => {
    pendingProgressRef.current = { id, page: pageNumber };
    if (progressTimerRef.current !== undefined) window.clearTimeout(progressTimerRef.current);
    progressTimerRef.current = window.setTimeout(flushProgress, PROGRESS_SAVE_DELAY);
  }, [flushProgress]);

  useEffect(() => flushProgress, [flushProgress]);

  const refresh = useCallback(() => setListRetry((value) => value + 1), []);

  const startEdit = (manga: Manga) => {
    setEditManga(manga);
    setEditTitle(manga.title);
    setEditStatus(manga.status);
    setEditCoverFiles([]);
  };

  const closeEdit = () => {
    setEditManga(null);
    setEditCoverFiles([]);
  };

  const askDelete = (manga: Manga) => {
    setDeleteManga(manga);
    setDeleteConfirmation("");
  };

  const handleEdit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!editManga || !editTitle.trim()) return;
    const formData = new FormData();
    formData.append("title", editTitle.trim());
    formData.append("status", editStatus);
    const coverFile = editCoverFiles[0]?.file;
    if (coverFile) formData.append("cover", coverFile);
    setSubmitting(true);
    try {
      await apiRequest(`/kai/manga/edit/${editManga.id}`, {
        method: "PUT",
        headers: authorization,
        body: formData,
      });
      closeEdit();
      refresh();
    } catch (requestError) {
      setError(localizeError(requestError, language));
    } finally {
      setSubmitting(false);
    }
  };

  const deleteConfirmed =
    deleteConfirmation.trim().toUpperCase() === text.deleteWord;

  const handleDelete = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!deleteManga || !deleteConfirmed) return;
    setSubmitting(true);
    try {
      await apiRequest(`/kai/manga/delete/${deleteManga.id}`, {
        method: "DELETE",
        headers: authorization,
      });
      setDeleteManga(null);
      setDeleteConfirmation("");
      if (mangas.length === 1 && page > 1) {
        setPage((current) => current - 1);
      } else {
        refresh();
      }
    } catch (requestError) {
      setError(localizeError(requestError, language));
    } finally {
      setSubmitting(false);
    }
  };

  const openReader = (manga: Manga, resume = false) => {
    setDetailsManga(null);
    const pageToOpen = resume
      ? Math.min(
          manga.page_count ?? 1,
          Math.max(1, manga.last_read_page || 1),
        )
      : 1;
    setReaderPage(pageToOpen);
    setPdfManga(manga);
    setMangas((current) =>
      current.map((item) => item.id === manga.id
        ? { ...item, last_read_page: pageToOpen, has_started_reading: true }
        : item),
    );
    saveProgress(manga.id, pageToOpen);
  };

  const closeReader = useCallback(() => {
    flushProgress();
    if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined);
    setPdfManga(null);
  }, [flushProgress]);

  const loadReaderPage = useCallback(
    (pageNumber: number) =>
      apiBlobRequest(`/kai/manga/page/${pdfMangaId}/${pageNumber}`, {
        headers: authorization,
      }),
    [authorization, pdfMangaId],
  );

  const goToPage = useCallback((nextPage: number) => {
    if (pdfMangaId === null) return;
    const total = pdfManga?.page_count ?? 1;
    if (nextPage < 1 || nextPage > total) return;
    setReaderPage(nextPage);
    setMangas((current) => current.map((manga) => (
      manga.id === pdfMangaId
        ? { ...manga, last_read_page: nextPage, has_started_reading: true }
        : manga
    )));
    saveProgress(pdfMangaId, nextPage);
  }, [pdfManga?.page_count, pdfMangaId, saveProgress]);

  const updateStatus = async (manga: Manga, nextStatus: MangaStatus) => {
    if (manga.status === nextStatus) return;
    setMangas((current) => current.map((item) => item.id === manga.id ? { ...item, status: nextStatus } : item));
    try {
      await apiRequest(`/kai/manga/edit/${manga.id}`, {
        method: "PUT",
        headers: { ...authorization, "Content-Type": "application/json" },
        body: JSON.stringify({ status: nextStatus }),
      });
      if (status) refresh();
    } catch (requestError) {
      setMangas((current) => current.map((item) => item.id === manga.id ? { ...item, status: manga.status } : item));
      setError(localizeError(requestError, language));
    }
  };

  const statusOptions = STATUS_OPTIONS.map((option) => ({
    value: option,
    label: statusLabels[option],
  }));
  const openLabel = (manga: Manga) =>
    manga.has_started_reading ? text.resume : text.startReading;

  const safeSortBy = SORT_FIELDS.includes(sortBy) ? sortBy : DEFAULT_SORT_BY;
  const safeSortOrder = order === "desc" ? "desc" : DEFAULT_SORT_ORDER;
  const sortSelection = `${safeSortBy}:${safeSortOrder}`;
  const tableSort: SortState | null = { key: safeSortBy, direction: safeSortOrder };
  const compactTable = useMediaQuery(COMPACT_TABLE_QUERY);
  const mediumTable = useMediaQuery(MEDIUM_TABLE_QUERY);
  const columns: TableColumn<Manga>[] = [
    {
      key: "cover",
      header: text.cover,
      width: "104px",
      align: "center",
      cell: (manga) => manga.cover_image ? (
        <Isolate>
          <button
            type="button"
            aria-label={text.coverPreview(manga.title)}
            onClick={() => setImagePreview(manga)}
            className="mx-auto grid h-[90px] w-[60px] cursor-zoom-in overflow-hidden border border-foreground bg-muted outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <Image src={manga.cover_image} alt="" width={104} height={152} unoptimized className="size-full object-cover" />
          </button>
        </Isolate>
      ) : (
        <CoverPlaceholder className="mx-auto h-[90px] w-[60px] border border-foreground" iconClassName="size-5" />
      ),
    },
    {
      key: "title",
      header: text.name,
      width: mediumTable ? undefined : "220px",
      sortable: true,
      cell: (manga) => (
        // w-0 + min-w-full: the text no longer sets the column's width, so a
        // long title truncates instead of pushing the table wider.
        <span className="block w-0 min-w-full truncate font-semibold" title={manga.title}>{manga.title}</span>
      ),
    },
    {
      key: "status",
      header: text.status,
      // 144px tag + the cell's 32px of padding.
      width: "176px",
      cell: (manga) => (
        <Isolate>
          <StatusPicker
            status={manga.status}
            labels={statusLabels}
            ariaLabel={text.statusFor(manga.title)}
            onChange={(next) => void updateStatus(manga, next)}
            className={STATUS_TAG_WIDTH}
          />
        </Isolate>
      ),
    },
    {
      key: "page_count",
      header: text.pages,
      width: "104px",
      align: "right",
      sortable: true,
      cell: (manga) => <span className="text-sm tabular-nums">{manga.page_count ?? "–"}</span>,
      sortValue: (manga) => manga.page_count ?? 0,
    },
    {
      key: "created_date",
      header: text.addedAt,
      width: "136px",
      sortable: true,
      cell: (manga) => (
        <span className="text-sm text-muted-foreground">{formatDate(manga.created_date, language)}</span>
      ),
    },
    {
      key: "last_read_page",
      header: text.lastRead,
      width: "120px",
      cell: (manga) => <span className="text-sm tabular-nums text-muted-foreground">{getReadCount(manga, text)}</span>,
    },
    {
      key: "actions",
      header: "",
      width: "76px",
      align: "center",
      cell: (manga) => (
        <Isolate>
          <MangaActions
            manga={manga}
            labels={text}
            onEdit={startEdit}
            onDelete={askDelete}
            onDetails={setDetailsManga}
            triggerClassName="size-10"
          />
        </Isolate>
      ),
    },
    {
      key: "resume",
      header: "",
      width: "76px",
      align: "center",
      cell: (manga) => (
        <Isolate>
          <Button
            type="button"
            size="icon-lg"
            aria-label={`${openLabel(manga)}: ${manga.title}`}
            title={openLabel(manga)}
            onClick={() => openReader(manga, manga.has_started_reading)}
          >
            <Play className="size-3.5 fill-current" />
          </Button>
        </Isolate>
      ),
    },
  ];
  // Tablets drop the two least important columns so the table fits without
  // scrolling sideways. Phones use MangaList instead.
  const visibleColumns = mediumTable
    ? columns.filter((column) => !["created_date", "last_read_page"].includes(column.key))
    : columns;

  const hasFilters = Boolean(search || status);
  return (
    <section className="mt-6">
      {/* Phones: search + view toggle on one row, the two pickers side by side
          below. From sm up the wrappers dissolve into one wrapping row. */}
      <div className="mb-6 flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
        <div className="flex min-w-0 items-center gap-2 sm:contents">
          <label className="relative min-w-0 flex-1 sm:w-72 sm:flex-none lg:w-80">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder={text.search}
              aria-label={text.search}
              className="pl-9"
            />
          </label>
          <Tabs
            value={view}
            onValueChange={(value) => {
              if (value === "cards" || value === "table") setView(value);
            }}
            className="shrink-0 sm:order-last sm:ml-auto"
          >
            <TabsList wrapperClassName="w-auto" aria-label={text.view}>
              <TabsTrigger value="cards" className="size-[38px] p-0" aria-label={text.cards} title={text.cards}>
                <Grid2X2 className="size-4" />
              </TabsTrigger>
              <TabsTrigger value="table" className="size-[38px] p-0" aria-label={text.table} title={text.table}>
                <List className="size-4" />
              </TabsTrigger>
            </TabsList>
          </Tabs>
        </div>
        <div className="grid grid-cols-2 gap-2 sm:contents">
          <SelectField
            value={status}
            ariaLabel={text.filterStatus}
            className="min-w-0 sm:w-44"
            contentClassName="w-[min(13rem,calc(100vw-2rem))]"
            options={[{ value: "", label: text.allStatuses }, ...statusOptions]}
            onValueChange={(value) => { setStatus(value); setPage(1); }}
          />
          {(view === "cards" || compactTable) && (
            <SelectField
              value={sortSelection}
              ariaLabel={text.sort}
              className="min-w-0 sm:w-44"
              contentClassName="w-[min(13rem,calc(100vw-2rem))]"
              align="end"
              options={[
                { value: "title:asc", label: text.nameAsc },
                { value: "title:desc", label: text.nameDesc },
                { value: "created_date:desc", label: text.newest },
                { value: "created_date:asc", label: text.oldest },
                { value: "page_count:desc", label: text.mostPages },
              ]}
              onValueChange={(value) => {
                const [field, direction] = value.split(":");
                if (isSortField(field) && (direction === "asc" || direction === "desc")) {
                  setSortBy(field);
                  setOrder(direction);
                  setPage(1);
                }
              }}
            />
          )}
        </div>
      </div>

      {error && (
        <div role="alert" className="mb-4 flex items-center justify-between gap-3 border-l-4 border-destructive bg-destructive/10 px-4 py-3 text-sm text-destructive">
          <span>{error}</span>
          <Button type="button" variant="destructive" size="sm" onClick={() => { setError(""); refresh(); }}>
            {copy.common.tryAgain}
          </Button>
        </div>
      )}

      {loading && mangas.length === 0 ? (
        <div role="status" className="flex min-h-64 items-center justify-center text-sm text-muted-foreground">
          <LoaderCircle className="mr-2 size-4 animate-spin" /> {text.loading}
        </div>
      ) : !loading && !error && mangas.length === 0 ? (
        <section className="tone flex min-h-72 flex-col items-center justify-center border-2 border-foreground px-6 py-10 text-center">
          <div className="max-w-md border-2 border-foreground bg-card px-6 py-7">
            <h2 className="text-lg font-bold">{hasFilters ? text.emptySearch : text.empty}</h2>
            {!hasFilters && (
              <>
                <p className="mt-2 text-sm leading-6 text-muted-foreground">{text.emptyDescription}</p>
                <Button asChild size="lg" className="mt-5"><Link href="/">{text.translateAdd}</Link></Button>
              </>
            )}
          </div>
        </section>
      ) : view === "table" && compactTable ? (
        <MangaList
          mangas={mangas}
          labels={text}
          statusLabels={statusLabels}
          loading={loading}
          onOpen={(manga) => openReader(manga, manga.has_started_reading)}
          onPreviewCover={setImagePreview}
          onStatusChange={(manga, next) => void updateStatus(manga, next)}
          onEdit={startEdit}
          onDelete={askDelete}
          onDetails={setDetailsManga}
        />
      ) : view === "table" ? (
        <Table
          data={mangas}
          columns={visibleColumns}
          getRowId={(manga) => String(manga.id)}
          sort={tableSort}
          onSortChange={(next) => {
            if (!next || !isSortField(next.key)) return;
            setSortBy(next.key);
            setOrder(next.direction);
            setPage(1);
          }}
          height={440}
          headerHeight={48}
          rowHeight={110}
          loading={loading}
          onRowClick={(manga) => openReader(manga, manga.has_started_reading)}
          skeletonRows={3}
          emptyState={text.noRows}
          className="min-w-full border-2 border-foreground bg-card"
          minColumnWidth={60}
          // Share the spare width between the columns instead of leaving
          // an empty block on the right.
          fillColumns
        />
      ) : (
        <div className={cn("grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-5 lg:grid-cols-4 xl:grid-cols-5", loading && "opacity-60")}>
          {mangas.map((manga) => (
            <article
              key={manga.id}
              tabIndex={0}
              aria-label={`${openLabel(manga)}: ${manga.title}`}
              onClick={(event) => {
                if (!event.currentTarget.contains(event.target as Node)) return;
                if (
                  event.target instanceof Element &&
                  event.target.closest("button, a, input, select, textarea, [role='button']")
                ) return;
                openReader(manga, manga.has_started_reading);
              }}
              onKeyDown={(event) => {
                if (event.target !== event.currentTarget) return;
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  openReader(manga, manga.has_started_reading);
                }
              }}
              // A cover is a framed panel with its caption underneath. The
              // accent bar on the bottom rule marks the one under the pointer.
              className="group relative flex cursor-pointer flex-col border-2 border-foreground bg-card outline-none after:pointer-events-none after:absolute after:-inset-x-0.5 after:-bottom-0.5 after:h-1.5 after:bg-primary after:opacity-0 after:transition-opacity hover:after:opacity-100 focus-within:z-30 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background focus-visible:after:opacity-100"
            >
              <div className="relative aspect-[2/3] overflow-hidden border-b-2 border-foreground bg-muted">
                {manga.cover_image ? (
                  <Image
                    src={manga.cover_image}
                    alt=""
                    fill
                    sizes="(max-width: 640px) 50vw, (max-width: 1024px) 33vw, 20vw"
                    unoptimized
                    className="absolute inset-0 size-full object-cover"
                  />
                ) : (
                  <CoverPlaceholder className="absolute inset-0" iconClassName="size-12 opacity-50" />
                )}

                {manga.cover_image && (
                  <button
                    type="button"
                    aria-label={text.coverPreview(manga.title)}
                    className="absolute inset-x-0 top-0 z-0 h-[52%] cursor-zoom-in outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
                    onClick={() => setImagePreview(manga)}
                  />
                )}

                <StatusPicker
                  status={manga.status}
                  labels={statusLabels}
                  ariaLabel={text.statusFor(manga.title)}
                  onChange={(next) => void updateStatus(manga, next)}
                  rootClassName="absolute left-0 top-0 z-10 max-w-full"
                  className="border-l-0 border-t-0"
                />
              </div>

              <div className="flex min-h-[4.75rem] items-start gap-1 py-2.5 pl-3 pr-1">
                <div className="min-w-0 flex-1">
                  <h2
                    title={manga.title}
                    className="line-clamp-2 text-sm font-semibold leading-snug"
                  >
                    {manga.title}
                  </h2>
                  <p className="mt-1 text-xs tabular-nums text-muted-foreground">
                    {getReadProgress(manga, text)}
                  </p>
                </div>
                <MangaActions
                  manga={manga}
                  labels={text}
                  onEdit={startEdit}
                  onDelete={askDelete}
                  onDetails={setDetailsManga}
                  triggerClassName="-mt-1 size-9 shrink-0"
                />
              </div>
            </article>
          ))}
        </div>
      )}

      {pagination && pagination.total_items > 0 && (
        <div className="mt-6 flex flex-col gap-3 border-t-2 border-foreground pt-4 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm tabular-nums text-muted-foreground">
            {text.showing(
              Math.min((pagination.current_page - 1) * pagination.per_page + 1, pagination.total_items),
              Math.min(pagination.current_page * pagination.per_page, pagination.total_items),
              pagination.total_items,
            )}
          </p>
          <div className="flex flex-wrap items-center justify-end gap-2">
            <span className="text-sm text-muted-foreground">{text.rows}</span>
            <SelectField
              value={String(perPage)}
              ariaLabel={text.rows}
              options={PER_PAGE_OPTIONS.map((size) => ({ value: String(size), label: String(size) }))}
              onValueChange={(value) => { setPerPage(Number(value)); setPage(1); }}
              className="w-20"
              contentClassName="w-20"
              side="top"
              align="end"
            />
            <Button type="button" variant="outline" size="icon-lg" aria-label={text.previous} title={text.previous} disabled={!pagination.has_prev || loading} onClick={() => setPage((current) => Math.max(1, current - 1))}>
              <ChevronLeft />
            </Button>
            <Button type="button" variant="outline" size="icon-lg" aria-label={text.next} title={text.next} disabled={!pagination.has_next || loading} onClick={() => setPage((current) => current + 1)}>
              <ChevronRight />
            </Button>
          </div>
        </div>
      )}

      {editManga && (
        <CenterModal title={text.editTitle} onClose={closeEdit} className="max-w-xl">
          <form className="space-y-4" onSubmit={handleEdit}>
            <label className="block space-y-1.5 text-sm font-semibold">
              {text.mangaTitle}
              <Input value={editTitle} onChange={(event) => setEditTitle(event.target.value)} maxLength={150} required />
            </label>
            <div className="space-y-1.5">
              <p className="text-sm font-semibold">{text.status}</p>
              <SelectField
                value={editStatus}
                ariaLabel={text.status}
                options={statusOptions}
                contentClassName="w-56"
                onValueChange={(value) => {
                  if (isStatus(value)) setEditStatus(value);
                }}
              />
            </div>
            <div className="space-y-1.5">
              <p className="text-sm font-semibold">{text.updateCover}</p>
              <AttachmentUpload
                value={editCoverFiles}
                onValueChange={setEditCoverFiles}
                accept=".png,.jpg,.jpeg,image/png,image/jpeg"
                multiple={false}
                maxFiles={1}
                maxFileSize={20 * 1024 * 1024}
                title={copy.upload.coverTitle}
                description={copy.upload.coverFormats}
                classNames={{ dropzone: "min-h-36 py-5" }}
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="ghost" size="lg" onClick={closeEdit}>{copy.common.cancel}</Button>
              <Button type="submit" size="lg" disabled={submitting || !editTitle.trim()}>
                {submitting ? <LoaderCircle className="animate-spin" /> : <Check />}
                {submitting ? text.saving : text.saveChanges}
              </Button>
            </div>
          </form>
        </CenterModal>
      )}

      {deleteManga && (
        <CenterModal title={text.deleteTitle} onClose={() => setDeleteManga(null)} className="max-w-md">
          <form className="space-y-4" onSubmit={handleDelete}>
            <p className="text-sm leading-6 text-muted-foreground">{text.deleteDescription}</p>
            <p className="border-l-4 border-foreground bg-muted px-3 py-2 text-sm font-semibold">{deleteManga.title}</p>
            <label className="block space-y-1.5 text-sm font-semibold">
              {text.typeDelete(text.deleteWord)}
              <Input value={deleteConfirmation} onChange={(event) => setDeleteConfirmation(event.target.value)} autoComplete="off" autoCapitalize="characters" />
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="ghost" size="lg" onClick={() => setDeleteManga(null)}>{copy.common.cancel}</Button>
              <Button type="submit" variant="destructive" size="lg" disabled={submitting || !deleteConfirmed}>
                {submitting ? <LoaderCircle className="animate-spin" /> : <Trash2 />} {submitting ? text.deleting : text.confirmDelete}
              </Button>
            </div>
          </form>
        </CenterModal>
      )}

      {detailsManga && (
        <CenterModal title={detailsManga.title} onClose={() => setDetailsManga(null)} className="max-w-md">
          <dl className="border-t-2 border-foreground">
            <DetailRow label={text.status}><StatusBadge status={detailsManga.status} labels={statusLabels} /></DetailRow>
            <DetailRow label={text.pages}>{detailsManga.page_count ?? "–"}</DetailRow>
            <DetailRow label={text.lastRead}>{getReadProgress(detailsManga, text)}</DetailRow>
            <DetailRow label={text.fileSize}>{formatFileSize(detailsManga.file_size_bytes)}</DetailRow>
            <DetailRow label={text.format}>PDF</DetailRow>
            <DetailRow label={text.addedAt}>{formatDate(detailsManga.created_date, language)}</DetailRow>
            <DetailRow label={text.updatedAt}>{formatDate(detailsManga.last_updated_date, language)}</DetailRow>
          </dl>
        </CenterModal>
      )}

      {imagePreview?.cover_image && (
        <CenterModal title={imagePreview.title} onClose={() => setImagePreview(null)} className="max-w-[min(92vw,28rem)] p-4 sm:p-5">
          <Image src={imagePreview.cover_image} alt={text.coverOf(imagePreview.title)} width={800} height={1200} unoptimized className="mx-auto aspect-[2/3] max-h-[min(74dvh,850px)] w-full border border-foreground object-contain" />
        </CenterModal>
      )}

      {pdfManga && (
        <CenterModal
          title={text.reader}
          showTitle={false}
          showCloseButton={false}
          onClose={closeReader}
          containerClassName="py-0 sm:py-8"
          className="flex h-[calc(100dvh-2rem)] max-w-6xl flex-col p-2 sm:h-[min(calc(100dvh-6rem),1100px)] sm:p-3"
        >
          {/* The reader draws its own close button in its toolbar row. */}
          <MangaReader
            key={pdfManga.id}
            title={pdfManga.title}
            pageCount={pdfManga.page_count}
            page={readerPage}
            loadPageImage={loadReaderPage}
            onPageChange={goToPage}
            onClose={closeReader}
            onDetails={() => setDetailsManga(pdfManga)}
            onEdit={() => startEdit(pdfManga)}
            onDelete={() => askDelete(pdfManga)}
            labels={copy.reader}
          />
        </CenterModal>
      )}
    </section>
  );
}
