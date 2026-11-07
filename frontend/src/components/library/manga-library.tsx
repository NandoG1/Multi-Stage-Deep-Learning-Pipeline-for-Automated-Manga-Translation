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
import {
  MorphSelect,
  MorphSelectContent,
  MorphSelectItem,
  MorphSelectTrigger,
  MorphSelectValue,
} from "@/components/motion/select-morph";
import { Tabs, TabsList, TabsTrigger } from "@/components/motion/tabs";
import { Table, type SortState, type TableColumn } from "@/components/motion/table";
import { MangaReader } from "@/components/library/manga-reader";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiBlobRequest, apiRequest } from "@/lib/api";
import { useMediaQuery } from "@/lib/hooks/use-media-query";
import { readerCopy } from "@/lib/reader-copy";
import { cn } from "@/lib/utils";

type MangaStatus = "Reading" | "On-Hold" | "Dropped" | "Plan to Read" | "Completed";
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
type LibraryLanguage = "EN" | "ID";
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

const COPY = {
  EN: {
    translateAdd: "Translate & add manga",
    search: "Search manga",
    sort: "Sort by",
    nameAsc: "Name A–Z",
    nameDesc: "Name Z–A",
    newest: "Newest first",
    oldest: "Oldest first",
    mostPages: "Most pages",
    allStatuses: "All statuses",
    title: "Name",
    cards: "Card view",
    table: "Table view",
    empty: "Your library is waiting",
    emptySearch: "No manga match these filters.",
    emptyDescription: "Upload a PDF or page image to add your first manga.",
    genericError: "Something went wrong. Please try again.",
    previous: "Previous page",
    next: "Next page",
    of: "of",
    showing: "Showing",
    rows: "Rows per page",
    details: "Details",
    edit: "Edit details",
    delete: "Delete manga",
    updateCover: "Update cover",
    mangaTitle: "Manga name",
    status: "Status",
    cancel: "Cancel",
    editTitle: "Edit manga details",
    saveChanges: "Save changes",
    deleteTitle: "Delete this manga?",
    deleteDescription: "This permanently deletes the manga and its PDF from your library.",
    typeDelete: "Type DELETE to confirm",
    confirmDelete: "Delete permanently",
    deleting: "Deleting…",
    pagesLabel: "Pages",
    fileSize: "File size",
    addedAt: "Created Date",
    updatedAt: "Last updated",
    cover: "Cover",
    actions: "Actions",
    pageCount: "Pages",
    resume: "Resume reading",
    readPage: "Last read",
    notStarted: "Not started",
    startReading: "Start reading",
    reader: "Manga reader",
    loading: "Loading your library…",
    retry: "Try again",
  },
  ID: {
    translateAdd: "Terjemahkan & tambah manga",
    search: "Cari manga",
    sort: "Urutkan",
    nameAsc: "Nama A–Z",
    nameDesc: "Nama Z–A",
    newest: "Terbaru",
    oldest: "Terlama",
    mostPages: "Halaman terbanyak",
    allStatuses: "Semua status",
    title: "Nama",
    cards: "Tampilan kartu",
    table: "Tampilan tabel",
    empty: "Perpustakaanmu masih kosong",
    emptySearch: "Tidak ada manga yang cocok dengan filter.",
    emptyDescription: "Unggah PDF atau gambar halaman untuk menambahkan manga.",
    genericError: "Terjadi kesalahan. Silakan coba lagi.",
    previous: "Halaman sebelumnya",
    next: "Halaman berikutnya",
    of: "dari",
    showing: "Menampilkan",
    rows: "Baris per halaman",
    details: "Detail",
    edit: "Edit detail",
    delete: "Hapus manga",
    updateCover: "Ubah sampul",
    mangaTitle: "Nama manga",
    status: "Status",
    cancel: "Batal",
    editTitle: "Edit detail manga",
    saveChanges: "Simpan perubahan",
    deleteTitle: "Hapus manga ini?",
    deleteDescription: "Manga dan PDF-nya akan dihapus permanen dari perpustakaan.",
    typeDelete: "Ketik DELETE untuk konfirmasi",
    confirmDelete: "Hapus permanen",
    deleting: "Menghapus…",
    pagesLabel: "Halaman",
    fileSize: "Ukuran file",
    addedAt: "Tanggal Dibuat",
    updatedAt: "Terakhir diperbarui",
    cover: "Sampul",
    actions: "Aksi",
    pageCount: "Halaman",
    resume: "Lanjutkan membaca",
    readPage: "Terakhir dibaca",
    notStarted: "Belum dibaca",
    startReading: "Mulai membaca",
    reader: "Pembaca manga",
    loading: "Memuat perpustakaan…",
    retry: "Coba lagi",
  },
} as const;

type Labels = (typeof COPY)[LibraryLanguage];

const STATUS_STYLES: Record<MangaStatus, string> = {
  "Reading": "bg-sky-200 text-sky-900 ring-1 ring-inset ring-sky-700/30 dark:bg-sky-700 dark:text-white dark:ring-sky-500",
  "Plan to Read": "bg-purple-200 text-purple-900 ring-1 ring-inset ring-purple-700/30 dark:bg-purple-700 dark:text-white dark:ring-purple-500",
  "Completed": "bg-emerald-200 text-emerald-900 ring-1 ring-inset ring-emerald-700/30 dark:bg-emerald-700 dark:text-white dark:ring-emerald-500",
  "On-Hold": "bg-amber-200 text-amber-900 ring-1 ring-inset ring-amber-700/30 dark:bg-amber-700 dark:text-white dark:ring-amber-500",
  "Dropped": "bg-rose-200 text-rose-900 ring-1 ring-inset ring-rose-700/30 dark:bg-rose-700 dark:text-white dark:ring-rose-500",
};

const STATUS_CHOICES = STATUS_OPTIONS.map((option) => ({ value: option, label: option }));

function getErrorMessage(error: unknown, fallback: string) {
  return error instanceof Error && error.message ? error.message : fallback;
}

function isSortField(value: string): value is SortField {
  return (SORT_FIELDS as string[]).includes(value);
}

function StatusBadge({ status }: { status: MangaStatus }) {
  return (
    <span className={`inline-flex w-fit items-center rounded-full px-2.5 py-1 text-[11px] font-semibold ${STATUS_STYLES[status]}`}>
      {status}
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

function ChoiceMenu({
  value,
  options,
  onValueChange,
  ariaLabel,
  label,
  triggerClassName = "",
  valueClassName = "",
  menuHeaderClassName = "",
  menuHeaderValueClassName = "",
  rootClassName = "w-fit",
  showIndicator = true,
  size = "md",
}: {
  value: string;
  options: { value: string; label: string }[];
  onValueChange: (value: string) => void;
  ariaLabel: string;
  label?: string;
  triggerClassName?: string;
  valueClassName?: string;
  menuHeaderClassName?: string;
  menuHeaderValueClassName?: string;
  rootClassName?: string;
  showIndicator?: boolean;
  size?: "sm" | "md";
}) {
  return (
    <MorphSelect
      value={value}
      onValueChange={onValueChange}
      showIndicator={showIndicator}
      portal
      className={rootClassName}
    >
      <MorphSelectTrigger
        aria-label={ariaLabel}
        className={`${size === "sm" ? "h-8" : "h-10"} justify-between rounded-xl border-border/70 bg-card px-3 text-sm font-medium ${triggerClassName}`}
      >
        <MorphSelectValue
          placeholder={label ?? value}
          className={`truncate ${valueClassName}`}
        />
      </MorphSelectTrigger>
      <MorphSelectContent
        className="max-h-64 overflow-y-auto"
        headerClassName={menuHeaderClassName}
        headerValueClassName={menuHeaderValueClassName}
      >
        {options.map((option) => (
          <MorphSelectItem key={option.value} value={option.value}>
            {option.label}
          </MorphSelectItem>
        ))}
      </MorphSelectContent>
    </MorphSelect>
  );
}

function OptionList({
  value,
  options,
  onSelect,
  optionClassName = "text-sm",
}: {
  value: string;
  options: { value: string; label: string }[];
  onSelect: (value: string) => void;
  optionClassName?: string;
}) {
  return (
    <div role="listbox" className="flex max-h-72 flex-col gap-0.5 overflow-y-auto">
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="option"
            aria-selected={selected}
            className={`flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left font-medium transition-colors hover:bg-muted ${selected ? "bg-muted" : ""} ${optionClassName}`}
            onClick={() => onSelect(option.value)}
          >
            <span className="whitespace-nowrap">{option.label}</span>
            {selected && <Check className="size-3.5 shrink-0" />}
          </button>
        );
      })}
    </div>
  );
}

function SelectField({
  value,
  options,
  onValueChange,
  ariaLabel,
  className = "w-full",
  contentClassName = "w-52",
  side = "bottom",
  align = "start",
  triggerClassName = "",
}: {
  value: string;
  options: { value: string; label: string }[];
  onValueChange: (value: string) => void;
  ariaLabel: string;
  className?: string;
  contentClassName?: string;
  side?: "top" | "bottom";
  align?: "start" | "end";
  triggerClassName?: string;
}) {
  const [open, setOpen] = useState(false);
  const current = options.find((option) => option.value === value);
  return (
    <div className={className}>
      <MorphPopover open={open} onOpenChange={setOpen} className="w-full">
        <MorphPopoverTrigger>
          <button
            type="button"
            aria-label={ariaLabel}
            aria-haspopup="listbox"
            aria-expanded={open}
            className={`flex h-10 w-full cursor-pointer items-center justify-between gap-2 rounded-xl border border-border/70 bg-card px-3 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${triggerClassName}`}
          >
            <span className="truncate">{current?.label ?? ""}</span>
            <ChevronDown className={`size-4 shrink-0 text-muted-foreground transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
          </button>
        </MorphPopoverTrigger>
        <MorphPopoverContent side={side} align={align} sideOffset={8} className={`${contentClassName} rounded-2xl p-1.5`}>
          <OptionList
            value={value}
            options={options}
            onSelect={(next) => { setOpen(false); onValueChange(next); }}
          />
        </MorphPopoverContent>
      </MorphPopover>
    </div>
  );
}

function StatusPicker({
  status,
  ariaLabel,
  onChange,
  className,
  rootClassName,
}: {
  status: MangaStatus;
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
            "flex h-9 w-28 cursor-pointer items-center justify-center whitespace-nowrap rounded-full px-2 text-[11px] font-bold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            STATUS_STYLES[status],
            className,
          )}
        >
          <span className="truncate">{status}</span>
        </button>
      </MorphPopoverTrigger>
      <MorphPopoverContent side="bottom" align="start" sideOffset={8} className="w-44 rounded-2xl p-1.5">
        <OptionList
          value={status}
          options={STATUS_CHOICES}
          optionClassName="text-xs font-semibold"
          onSelect={(next) => { setOpen(false); onChange(next as MangaStatus); }}
        />
      </MorphPopoverContent>
    </MorphPopover>
  );
}

function getReadProgress(manga: Manga, labels: Labels) {
  return manga.has_started_reading
    ? `${manga.last_read_page}/${manga.page_count ?? "—"}`
    : labels.notStarted;
}

function formatDate(date: string | null, language: LibraryLanguage) {
  if (!date) return "—";
  const parsed = new Date(date);
  if (Number.isNaN(parsed.getTime())) return "—";
  return new Intl.DateTimeFormat(language === "ID" ? "id-ID" : "en-US", {
    dateStyle: "medium",
  }).format(parsed);
}

function formatFileSize(bytes: number) {
  if (bytes <= 0) return "—";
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
        closeButtonLabel="Close"
        showCloseButton={showCloseButton}
        containerClassName={containerClassName}
        className={`max-h-[calc(100dvh-2rem)] overflow-y-auto overscroll-contain rounded-[28px] bg-card p-5 shadow-2xl sm:p-7 ${className}`}
      >
        {showTitle && title && (
          <header className="mb-5 flex justify-center px-9">
            <h2 className="text-center text-xl font-semibold tracking-tight">{title}</h2>
          </header>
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
  triggerClassName = "size-10 rounded-full",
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
          aria-label={`${labels.actions}: ${manga.title}`}
          className={triggerClassName}
        >
          <MoreHorizontal />
        </Button>
      </MorphPopoverTrigger>
      <MorphPopoverContent side="bottom" align="end" className="w-44 rounded-2xl p-1.5">
        {onDetails && (
          <button
            type="button"
            className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-sm hover:bg-muted"
            onClick={() => { setOpen(false); onDetails(manga); }}
          >
            <Info className="size-4" /> {labels.details}
          </button>
        )}
        <button
          type="button"
          className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-sm hover:bg-muted"
          onClick={() => { setOpen(false); onEdit(manga); }}
        >
          <Pencil className="size-4" /> {labels.edit}
        </button>
        <button
          type="button"
          className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-sm text-destructive hover:bg-destructive/10"
          onClick={() => { setOpen(false); onDelete(manga); }}
        >
          <Trash2 className="size-4" /> {labels.delete}
        </button>
      </MorphPopoverContent>
    </MorphPopover>
  );
}

function DetailItem({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0 rounded-2xl bg-muted/55 p-3.5">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <div className="mt-1.5 truncate text-sm font-medium">{children}</div>
    </div>
  );
}

/** The table view on phones: one stacked row per manga, no sideways scrolling. */
function MangaList({
  mangas,
  labels,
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
      className={`overflow-hidden rounded-[24px] border border-border bg-card transition-opacity ${loading ? "opacity-60" : ""}`}
    >
      {mangas.map((manga) => {
        const openLabel = manga.has_started_reading ? labels.resume : labels.startReading;
        return (
          <li
            key={manga.id}
            className="flex items-center gap-3 border-b border-border/70 p-3 last:border-b-0"
          >
            {manga.cover_image ? (
              <button
                type="button"
                aria-label={`Preview cover for ${manga.title}`}
                onClick={() => onPreviewCover(manga)}
                className="h-[72px] w-12 shrink-0 overflow-hidden rounded-lg bg-muted/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <Image src={manga.cover_image} alt="" width={96} height={144} unoptimized className="size-full object-cover" />
              </button>
            ) : (
              <span className="grid h-[72px] w-12 shrink-0 place-items-center rounded-lg bg-muted/70">
                <BookOpen className="size-5 text-muted-foreground" />
              </span>
            )}
            <div className="min-w-0 flex-1">
              <button
                type="button"
                onClick={() => onOpen(manga)}
                className="block w-full rounded-md text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <span className="line-clamp-2 text-sm font-medium leading-snug" title={manga.title}>
                  {manga.title}
                </span>
              </button>
              <div className="mt-2 flex min-w-0 items-center gap-2">
                <StatusPicker
                  status={manga.status}
                  ariaLabel={`${labels.status}: ${manga.title}`}
                  onChange={(next) => onStatusChange(manga, next)}
                  rootClassName="min-w-0"
                  className="h-8 w-auto max-w-full px-3"
                />
                <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                  {getReadProgress(manga, labels)}
                </span>
              </div>
            </div>
            <div className="flex shrink-0 flex-col items-center gap-1">
              <Button
                type="button"
                variant="secondary"
                size="icon"
                aria-label={`${openLabel}: ${manga.title}`}
                title={openLabel}
                className="size-10 rounded-full bg-primary/10 text-primary hover:bg-primary/20"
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
                triggerClassName="size-10 rounded-full"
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
  language: LibraryLanguage;
  initialSortBy?: SortField;
  initialSortOrder?: SortOrder;
}) {
  const text = COPY[language];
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
        setError(getErrorMessage(requestError, text.genericError));
      })
      .finally(() => {
        window.clearTimeout(loadingTimer);
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
      window.clearTimeout(loadingTimer);
    };
  }, [authorization, page, perPage, status, search, sortBy, order, listRetry, text.genericError]);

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
      setError(getErrorMessage(requestError, text.genericError));
    });
  }, [authorization, text.genericError]);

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
      setError(getErrorMessage(requestError, text.genericError));
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!deleteManga || deleteConfirmation !== "DELETE") return;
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
      setError(getErrorMessage(requestError, text.genericError));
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
      setError(getErrorMessage(requestError, text.genericError));
    }
  };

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
      width: "112px",
      align: "center",
      cell: (manga) => manga.cover_image ? (
        <Isolate>
          <button
            type="button"
            aria-label={`Preview cover for ${manga.title}`}
            onClick={() => setImagePreview(manga)}
            className={`mx-auto grid overflow-hidden rounded-lg bg-muted/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring h-[96px] w-[64px]`}
          >
            <Image src={manga.cover_image} alt="" width={104} height={152} unoptimized className="size-full object-cover" />
          </button>
        </Isolate>
      ) : (
        <span className={`mx-auto grid place-items-center overflow-hidden rounded-lg bg-muted/70 h-[88px] w-[58px]`}>
          <BookOpen className="m-auto size-5 text-muted-foreground" />
        </span>
      ),
    },
    {
      key: "title",
      header: text.title,
      width: mediumTable ? undefined : "220px",
      sortable: true,
      cell: (manga) => (
        // w-0 + min-w-full: the text no longer sets the column's width, so a
        // long title truncates instead of pushing the table wider.
        <span className="block w-0 min-w-full truncate font-medium" title={manga.title}>{manga.title}</span>
      ),
    },
    {
      key: "status",
      header: text.status,
      width: "112px",
      align: "center",
      cell: (manga) => (
        <Isolate>
          <StatusPicker
            status={manga.status}
            ariaLabel={`${text.status}: ${manga.title}`}
            onChange={(next) => void updateStatus(manga, next)}
          />
        </Isolate>
      ),
    },
    {
      key: "page_count",
      header: text.pageCount,
      width: "84px",
      align: "right",
      sortable: true,
      cell: (manga) => <span className="text-sm tabular-nums">{manga.page_count ?? "—"}</span>,
      sortValue: (manga) => manga.page_count ?? 0,
    },
    {
      key: "created_date",
      header: text.addedAt,
      width: "120px",
      sortable: true,
      cell: (manga) => (
        <span className="text-xs text-muted-foreground">{formatDate(manga.created_date, language)}</span>
      ),
    },
    {
      key: "last_read_page",
      header: text.readPage,
      width: "90px",
      align: "center",
      cell: (manga) => <span className="text-xs text-muted-foreground">{getReadProgress(manga, text)}</span>,
    },
    {
      key: "actions",
      header: "",
      width: "64px",
      align: "center",
      cell: (manga) => (
        <Isolate>
          <MangaActions
            manga={manga}
            labels={text}
            onEdit={startEdit}
            onDelete={askDelete}
            onDetails={setDetailsManga}
            triggerClassName="size-10 rounded-full"
          />
        </Isolate>
      ),
    },
    {
      key: "resume",
      header: "",
      width: "60px",
      align: "center",
      cell: (manga) => (
        <Isolate>
          <Button
            type="button"
            variant="secondary"
            size="icon"
            aria-label={`${manga.has_started_reading ? text.resume : text.startReading}: ${manga.title}`}
            title={manga.has_started_reading ? text.resume : text.startReading}
            className="size-10 rounded-full bg-primary/10 text-primary hover:bg-primary/20"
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
    <section className="mt-10">
      {/* Phones: search + view toggle on one row, the two pickers side by side
          below. From sm up the wrappers dissolve into one wrapping row. */}
      <div className="mb-5 flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
        <div className="flex min-w-0 items-center gap-2 sm:contents">
          <label className="relative min-w-0 flex-1 sm:w-72 sm:flex-none lg:w-80">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder={text.search}
              aria-label={text.search}
              className="h-10 rounded-full bg-card pl-9"
            />
          </label>
          <Tabs
            value={view}
            onValueChange={(value) => {
              if (value === "cards" || value === "table") setView(value);
            }}
            className="flex h-10 shrink-0 items-center rounded-full border border-border/70 bg-card p-0.5 sm:order-last sm:ml-auto"
          >
            <TabsList
              className="h-9 gap-0.5 rounded-full bg-transparent p-0.5"
              wrapperClassName="w-auto"
              aria-label="Library view"
            >
              <TabsTrigger value="cards" className="size-8 p-0" aria-label={text.cards}>
                <Grid2X2 className="size-4" />
              </TabsTrigger>
              <TabsTrigger value="table" className="size-8 p-0" aria-label={text.table}>
                <List className="size-4" />
              </TabsTrigger>
            </TabsList>
          </Tabs>
        </div>
        <div className="grid grid-cols-2 gap-2 sm:contents">
          <SelectField
            value={status}
            ariaLabel={text.status}
            className="min-w-0 sm:w-40"
            contentClassName="w-[min(13rem,calc(100vw-2rem))]"
            options={[{ value: "", label: text.allStatuses }, ...STATUS_CHOICES]}
            onValueChange={(value) => { setStatus(value); setPage(1); }}
          />
          {(view === "cards" || compactTable) && (
            <SelectField
              value={sortSelection}
              ariaLabel={text.sort}
              className="min-w-0 sm:w-40"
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
        <div role="alert" className="mb-4 flex items-center justify-between gap-3 rounded-2xl border border-destructive/20 bg-destructive/5 px-4 py-3 text-sm text-destructive">
          <span>{error}</span>
          <Button type="button" variant="outline" size="sm" className="rounded-full" onClick={() => { setError(""); refresh(); }}>
            {text.retry}
          </Button>
        </div>
      )}

      {loading && mangas.length === 0 ? (
        <div className="flex min-h-64 items-center justify-center text-sm text-muted-foreground">
          <LoaderCircle className="mr-2 size-4 animate-spin" /> {text.loading}
        </div>
      ) : !loading && !error && mangas.length === 0 ? (
        <section className="flex min-h-64 flex-col items-center justify-center rounded-[28px] border border-dashed border-border bg-card px-6 text-center">
          <span className="grid size-12 place-items-center rounded-2xl bg-muted">
            {hasFilters ? <Search className="size-5 text-muted-foreground" /> : <BookOpen className="size-5 text-muted-foreground" />}
          </span>
          <h2 className="mt-4 text-lg font-semibold">{hasFilters ? text.emptySearch : text.empty}</h2>
          {!hasFilters && (
            <>
              <p className="mt-1 max-w-sm text-sm text-muted-foreground">{text.emptyDescription}</p>
              <Button asChild className="mt-5 rounded-full"><Link href="/">{text.translateAdd}</Link></Button>
            </>
          )}
        </section>
      ) : view === "table" && compactTable ? (
        <MangaList
          mangas={mangas}
          labels={text}
          loading={loading}
          onOpen={(manga) => openReader(manga, manga.has_started_reading)}
          onPreviewCover={setImagePreview}
          onStatusChange={(manga, next) => void updateStatus(manga, next)}
          onEdit={startEdit}
          onDelete={askDelete}
          onDetails={setDetailsManga}
        />
      ) : view === "table" ? (
        <div className="rounded-[24px] bg-card">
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
            headerHeight={56}
            rowHeight={116}
            loading={loading}
            onRowClick={(manga) => openReader(manga, manga.has_started_reading)}
            skeletonRows={3}
            emptyState={text.emptySearch}
            className="min-w-full rounded-[24px] border-border bg-card"
            minColumnWidth={64}
            // Share the spare width between the columns instead of leaving
            // an empty block on the right.
            fillColumns
          />
        </div>
      ) : (
        <div className={`grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4 lg:grid-cols-4 xl:grid-cols-5 ${loading ? "opacity-60" : ""}`}>
          {mangas.map((manga) => (
            <article
              key={manga.id}
              tabIndex={0}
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
              className="group relative isolate aspect-[2/3] cursor-pointer overflow-hidden rounded-[26px] border border-border/60 bg-muted transition-transform duration-300 [corner-shape:squircle] hover:-translate-y-0.5 focus-within:z-30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              {manga.cover_image ? (
                <Image
                  src={manga.cover_image}
                  alt=""
                  fill
                  sizes="(max-width: 640px) 50vw, (max-width: 1024px) 33vw, 20vw"
                  unoptimized
                  className="absolute inset-0 size-full object-cover transition-transform duration-500 group-hover:scale-[1.04]"
                />
              ) : (
                <div className="absolute inset-0 grid place-items-center bg-gradient-to-br from-muted to-muted/40">
                  <BookOpen className="size-14 text-muted-foreground/35" />
                </div>
              )}

              {manga.cover_image && (
                <button
                  type="button"
                  aria-label={`Preview cover for ${manga.title}`}
                  className="absolute inset-x-0 top-0 z-0 h-[52%] cursor-zoom-in"
                  onClick={() => setImagePreview(manga)}
                >
                  <span className="sr-only">{text.cover}</span>
                </button>
              )}

              <div className="absolute inset-x-2.5 top-2.5 z-10 flex items-center justify-between gap-2">
                {/* Half-width phone cards are ~160px: the pill shrinks to fit
                    beside the menu instead of overlapping it. */}
                <StatusPicker
                  status={manga.status}
                  ariaLabel={`${text.status}: ${manga.title}`}
                  onChange={(next) => void updateStatus(manga, next)}
                  rootClassName="min-w-0"
                  className="h-8 w-auto max-w-full px-3 sm:h-9 sm:w-28 sm:px-2"
                />
                <div className="shrink-0 rounded-full bg-black/40 backdrop-blur-md">
                  <MangaActions
                    manga={manga}
                    labels={text}
                    onEdit={startEdit}
                    onDelete={askDelete}
                    onDetails={setDetailsManga}
                    triggerClassName="size-9 rounded-full text-white hover:bg-white/15 hover:text-white sm:size-10"
                  />
                </div>
              </div>

              <div className="absolute inset-x-0 bottom-0 z-[5] h-[42%] bg-gradient-to-t from-black/90 via-black/40 to-transparent" />
              <div className="absolute inset-x-0 bottom-0 z-10 flex items-end justify-between gap-2 p-3.5 sm:p-4">
                <h2
                  title={manga.title}
                  className="line-clamp-2 min-w-0 flex-1 text-sm font-semibold leading-snug text-white [text-shadow:0_1px_8px_rgb(0_0_0/0.85)] sm:text-base"
                >
                  {manga.title}
                </h2>
                <div className="flex shrink-0 items-center gap-1.5">
                  <Button
                      type="button"
                      variant="default"
                      size="icon"
                      aria-label={`${manga.has_started_reading ? text.resume : text.startReading}: ${manga.title}`}
                      title={manga.has_started_reading ? text.resume : text.startReading}
                      className="size-10 rounded-[12px] bg-primary text-primary-foreground shadow-md hover:bg-primary/90"
                      onClick={() => openReader(manga, manga.has_started_reading)}
                    >
                      <Play className="size-4 fill-current" />
                    </Button>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      {pagination && pagination.total_items > 0 && (
        <div className="mt-5 flex flex-col gap-3 rounded-2xl border border-border bg-card/70 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-xs text-muted-foreground">
            {text.showing}{" "}
            {Math.min((pagination.current_page - 1) * pagination.per_page + 1, pagination.total_items)}–
            {Math.min(pagination.current_page * pagination.per_page, pagination.total_items)}{" "}
            {text.of} {pagination.total_items}
          </p>
          <div className="flex flex-wrap items-center justify-end gap-2">
            <span className="text-xs text-muted-foreground">{text.rows}</span>
            <SelectField
              value={String(perPage)}
              ariaLabel={text.rows}
              options={PER_PAGE_OPTIONS.map((size) => ({ value: String(size), label: String(size) }))}
              onValueChange={(value) => { setPerPage(Number(value)); setPage(1); }}
              className="w-16"
              contentClassName="w-20"
              side="top"
              align="end"
              triggerClassName="h-10 rounded-full px-3 text-xs"
            />
            <Button type="button" variant="outline" size="icon" aria-label={text.previous} disabled={!pagination.has_prev || loading} className="size-10 rounded-full" onClick={() => setPage((current) => Math.max(1, current - 1))}>
              <ChevronLeft />
            </Button>
            <Button type="button" variant="outline" size="icon" aria-label={text.next} disabled={!pagination.has_next || loading} className="size-10 rounded-full" onClick={() => setPage((current) => current + 1)}>
              <ChevronRight />
            </Button>
          </div>
        </div>
      )}

      {editManga && (
        <CenterModal title={text.editTitle} onClose={closeEdit} className="max-w-xl">
          <form className="space-y-4" onSubmit={handleEdit}>
            <label className="block space-y-1.5 text-sm font-medium">
              {text.mangaTitle}
              <Input value={editTitle} onChange={(event) => setEditTitle(event.target.value)} maxLength={150} required className="h-10 rounded-xl" />
            </label>
            <div className="space-y-1.5">
              <p className="text-sm font-medium">{text.status}</p>
              <ChoiceMenu
                value={editStatus}
                ariaLabel={text.status}
                options={STATUS_CHOICES}
                onValueChange={(value) => setEditStatus(value as MangaStatus)}
                triggerClassName="w-full"
              />
            </div>
            <div className="space-y-1.5">
              <p className="text-sm font-medium">{text.updateCover}</p>
              <AttachmentUpload
                value={editCoverFiles}
                onValueChange={setEditCoverFiles}
                accept=".png,.jpg,.jpeg,image/png,image/jpeg"
                multiple={false}
                maxFiles={1}
                maxFileSize={20 * 1024 * 1024}
                title={text.updateCover}
                description="PNG, JPG, JPEG · Up to 20 MB"
                classNames={{ dropzone: "min-h-32 rounded-xl bg-muted/40", row: "rounded-lg border-border bg-background" }}
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="ghost" className="rounded-full" onClick={closeEdit}>{text.cancel}</Button>
              <Button type="submit" className="rounded-full" disabled={submitting || !editTitle.trim()}>
                {submitting ? <LoaderCircle className="animate-spin" /> : <Check />} {text.saveChanges}
              </Button>
            </div>
          </form>
        </CenterModal>
      )}

      {deleteManga && (
        <CenterModal title={text.deleteTitle} onClose={() => setDeleteManga(null)} className="max-w-md">
          <form className="space-y-4" onSubmit={handleDelete}>
            <p className="text-sm leading-6 text-muted-foreground">{text.deleteDescription}</p>
            <p className="rounded-xl bg-muted/70 px-3 py-2 text-sm font-semibold">{deleteManga.title}</p>
            <label className="block space-y-1.5 text-sm font-medium">
              {text.typeDelete}
              <Input value={deleteConfirmation} onChange={(event) => setDeleteConfirmation(event.target.value)} autoComplete="off" className="h-10 rounded-xl" />
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="ghost" className="rounded-full" onClick={() => setDeleteManga(null)}>{text.cancel}</Button>
              <Button type="submit" variant="destructive" className="rounded-full" disabled={submitting || deleteConfirmation !== "DELETE"}>
                {submitting ? <LoaderCircle className="animate-spin" /> : <Trash2 />} {submitting ? text.deleting : text.confirmDelete}
              </Button>
            </div>
          </form>
        </CenterModal>
      )}

      {detailsManga && (
        <CenterModal title={detailsManga.title} onClose={() => setDetailsManga(null)} className="max-w-lg">
          <div className="grid gap-4 sm:grid-cols-2">
            <DetailItem label={text.status}><StatusBadge status={detailsManga.status} /></DetailItem>
            <DetailItem label={text.pagesLabel}>{detailsManga.page_count ?? "—"}</DetailItem>
            <DetailItem label={text.readPage}>{getReadProgress(detailsManga, text)}</DetailItem>
            <DetailItem label={text.fileSize}>{formatFileSize(detailsManga.file_size_bytes)}</DetailItem>
            <DetailItem label={text.addedAt}>{formatDate(detailsManga.created_date, language)}</DetailItem>
            <DetailItem label={text.updatedAt}>{formatDate(detailsManga.last_updated_date, language)}</DetailItem>
            <DetailItem label="Format">PDF</DetailItem>
          </div>
        </CenterModal>
      )}

      {imagePreview?.cover_image && (
        <CenterModal title={imagePreview.title} onClose={() => setImagePreview(null)} className="max-w-[min(92vw,28rem)] bg-background/95 p-3 sm:p-4">
          <Image src={imagePreview.cover_image} alt={`${imagePreview.title} cover`} width={800} height={1200} unoptimized className="mx-auto aspect-[2/3] max-h-[min(78dvh,850px)] w-full rounded-xl object-contain" />
        </CenterModal>
      )}

      {pdfManga && (
        <CenterModal
          title={text.reader}
          showTitle={false}
          showCloseButton={false}
          onClose={closeReader}
          containerClassName="py-0 sm:py-8"
          className="flex h-[calc(100dvh-2rem)] max-w-6xl flex-col p-2 sm:h-[min(calc(100dvh-6rem),1100px)] sm:p-5"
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
            labels={readerCopy[language]}
          />
        </CenterModal>
      )}
    </section>
  );
}