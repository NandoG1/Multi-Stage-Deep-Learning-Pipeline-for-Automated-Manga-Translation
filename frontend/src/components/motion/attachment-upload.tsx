"use client";

import {
  Check,
  FileText,
  GripVertical,
  LoaderCircle,
  Paperclip,
  Upload,
  X,
} from "lucide-react";
import {
  AnimatePresence,
  LayoutGroup,
  motion,
  Reorder,
  useDragControls,
  useReducedMotion,
} from "motion/react";
import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type PointerEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { useCopy } from "@/components/language-provider";
import { Tooltip } from "@/components/motion/tooltip";
import { PdfPreview } from "@/components/motion/pdf-preview";
import { EASE_OUT, SPRING_LAYOUT } from "@/lib/ease";
import { PresenceGate } from "@/lib/presence-gate";
import { cn } from "@/lib/utils";

export type AttachmentRejectReason = "too-large" | "max-files";

export type AttachmentUploadItem = {
  id: string;
  name: string;
  kind: "file" | "image";
  size: number;
  url: string;
  file: File;
};

export interface AttachmentUploadProps {
  value: AttachmentUploadItem[];
  onValueChange: (items: AttachmentUploadItem[]) => void;
  onReorder?: (items: AttachmentUploadItem[]) => void;
  onFilesAdded?: (items: AttachmentUploadItem[], files: File[]) => void;
  onFilesRejected?: (files: File[], reason: AttachmentRejectReason) => void;
  accept: string;
  multiple: boolean;
  maxFiles: number;
  maxFileSize: number;
  maxTotalFileSize?: number;
  title?: string;
  description?: string;
  itemNoun?: "pages" | "files";
  toolbar?: ReactNode;
  dropzoneClassName?: string;
}

const ITEM_TRANSITION = { duration: 0.2, ease: EASE_OUT } as const;
const UPLOAD_PROGRESS_MS = 900;
const UPLOAD_COMPLETE_HOLD_MS = 1000;
const REMOVE_PENDING_MS = 420;

const ICON_BUTTON =
  "grid size-9 shrink-0 place-items-center outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring";

function formatBytes(bytes: number) {
  if (bytes <= 0) return null;

  const units = ["B", "KB", "MB", "GB"];
  const exponent = Math.min(
    Math.floor(Math.log(bytes) / Math.log(1024)),
    units.length - 1,
  );
  const value = bytes / 1024 ** exponent;

  return `${value >= 10 || exponent === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[exponent]}`;
}

function inferKind(file: File): AttachmentUploadItem["kind"] {
  const extension = file.name.split(".").pop()?.toLowerCase();
  if (
    file.type.startsWith("image/") ||
    (extension && ["png", "jpg", "jpeg"].includes(extension))
  ) return "image";
  return "file";
}

function isPdf(item: AttachmentUploadItem) {
  return item.file.type === "application/pdf" || /\.pdf$/i.test(item.name);
}

type RowActionState = "idle" | "uploading" | "complete" | "removing";

function RowAction({
  label,
  onClick,
  state,
  reduce,
}: {
  label: string;
  onClick: () => void;
  state: RowActionState;
  reduce: boolean;
}) {
  const copy = useCopy().upload;

  if (state === "uploading") {
    return <span aria-hidden="true" className="size-9 shrink-0" />;
  }

  if (state === "complete") {
    return (
      <Tooltip content={copy.added}>
        <motion.span
          role="status"
          aria-label={copy.addedItem(label)}
          initial={reduce ? { opacity: 0 } : { opacity: 0, scale: 0.75 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={ITEM_TRANSITION}
          className="grid size-9 shrink-0 place-items-center text-(--color-success)"
        >
          <Check className="size-4" />
        </motion.span>
      </Tooltip>
    );
  }

  if (state === "removing") {
    return (
      <Tooltip content={copy.removing}>
        <span
          role="status"
          aria-label={copy.removingItem(label)}
          className="grid size-9 shrink-0 place-items-center text-muted-foreground"
        >
          <motion.span
            animate={reduce ? undefined : { rotate: 360 }}
            transition={{
              duration: 0.7,
              ease: "linear",
              repeat: Infinity,
            }}
            className="grid place-items-center"
          >
            <LoaderCircle className="size-4" />
          </motion.span>
        </span>
      </Tooltip>
    );
  }

  return (
    <Tooltip content={copy.remove}>
      <button
        type="button"
        aria-label={copy.removeItem(label)}
        onClick={onClick}
        className={cn(
          ICON_BUTTON,
          "text-muted-foreground hover:bg-foreground hover:text-background",
        )}
      >
        <X className="size-4" />
      </button>
    </Tooltip>
  );
}

const THUMBNAIL = "h-12 w-9 shrink-0";

function ImageThumbnail({
  item,
  layoutId,
  onPreview,
  onDragHandle,
  sortable,
}: {
  item: AttachmentUploadItem;
  layoutId?: string;
  onPreview: (item: AttachmentUploadItem) => void;
  onDragHandle: (event: PointerEvent<HTMLElement>) => void;
  sortable: boolean;
}) {
  const copy = useCopy().upload;

  return (
    <Tooltip
      delay={160}
      className="border-2 bg-card p-1 text-foreground"
      content={
        <span className="block w-32">
          <img src={item.url} alt="" className="h-44 w-full object-cover" />
          <span className="block pt-1 text-center text-[11px] font-medium text-muted-foreground">
            {copy.preview}
          </span>
        </span>
      }
    >
      <button
        type="button"
        aria-label={copy.previewItem(item.name)}
        onPointerDown={onDragHandle}
        onClick={(event) => {
          event.currentTarget.blur();
          onPreview(item);
        }}
        className={cn(
          THUMBNAIL,
          "relative overflow-hidden border border-foreground/40 bg-muted outline-none transition-colors hover:border-foreground focus-visible:ring-2 focus-visible:ring-ring",
          sortable && "touch-none",
        )}
      >
        <motion.img
          layoutId={layoutId}
          src={item.url}
          alt=""
          draggable={false}
          className="size-full object-cover"
          transition={{ layout: SPRING_LAYOUT }}
        />
      </button>
    </Tooltip>
  );
}

function PdfThumbnail({
  item,
  onPreview,
}: {
  item: AttachmentUploadItem;
  onPreview: (item: AttachmentUploadItem) => void;
}) {
  const copy = useCopy().upload;
  return (
    <button
      type="button"
      aria-label={copy.previewItem(item.name)}
      onClick={(event) => {
        event.currentTarget.blur();
        onPreview(item);
      }}
      className={cn(
        THUMBNAIL,
        "grid place-items-center border border-foreground/40 bg-muted text-muted-foreground outline-none transition-colors hover:border-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring",
      )}
    >
      <FileText className="size-4" />
    </button>
  );
}

function ImagePreviewDialog({
  item,
  layoutId,
  onClose,
  reduce,
}: {
  item: AttachmentUploadItem | null;
  layoutId?: string;
  onClose: () => void;
  reduce: boolean;
}) {
  const copy = useCopy().upload;
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!item) return;

    const previousFocus =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeRef.current?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
      if (event.key === "Tab") {
        event.preventDefault();
        closeRef.current?.focus();
      }
    };
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = previousOverflow;
      previousFocus?.focus();
    };
  }, [item, onClose]);

  if (typeof document === "undefined") return null;

  const pdf = item ? isPdf(item) : false;
  const content =
    item && (pdf || item.kind === "image") ? (
      <PresenceGate>
        {({ isPresent, gate }) => (
          <div
            inert={!isPresent}
            className="pointer-events-none fixed left-0 top-0 z-[10000] size-0"
          >
            <motion.button
              type="button"
              aria-label={copy.closePreview}
              tabIndex={-1}
              className="pointer-events-auto fixed inset-0 size-full cursor-default bg-black/75"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={reduce ? undefined : { opacity: 0 }}
              transition={{ duration: reduce ? 0.1 : 0.2, ease: EASE_OUT }}
              {...gate}
              onClick={onClose}
            />

            <div className="fixed inset-4 flex items-center justify-center sm:inset-8">
              <motion.div
                role="dialog"
                aria-modal="true"
                aria-label={copy.previewOf(item.name)}
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={reduce ? undefined : { opacity: 0 }}
                transition={ITEM_TRANSITION}
                {...gate}
                className="pointer-events-auto relative"
              >
                {pdf ? (
                  <PdfPreview
                    src={item.url}
                    title={copy.previewOf(item.name)}
                    className="h-[88vh] w-[min(90vw,900px)] bg-background"
                  />
                ) : (
                  <motion.img
                    layoutId={reduce ? undefined : layoutId}
                    src={item.url}
                    alt={item.name}
                    className="max-h-[90vh] max-w-[90vw] border-2 border-foreground bg-background object-contain"
                    transition={{ layout: SPRING_LAYOUT }}
                  />
                )}
                <motion.button
                  ref={closeRef}
                  type="button"
                  aria-label={copy.closePreview}
                  onClick={onClose}
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={reduce ? undefined : { opacity: 0 }}
                  transition={ITEM_TRANSITION}
                  className="absolute -right-3 -top-3 grid size-9 place-items-center border-2 border-foreground bg-background text-foreground outline-none transition-colors hover:bg-foreground hover:text-background focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <X className="size-4" />
                </motion.button>
              </motion.div>
            </div>
          </div>
        )}
      </PresenceGate>
    ) : null;

  return createPortal(
    reduce ? content : <AnimatePresence>{content}</AnimatePresence>,
    document.body,
  );
}

function AttachmentRow({
  item,
  uploading,
  uploadComplete,
  removing,
  arrivalIndex,
  imageLayoutId,
  onImagePreview,
  onRemove,
  reduce,
  sortable,
  pageNumber,
  onStep,
}: {
  item: AttachmentUploadItem;
  uploading: boolean;
  uploadComplete: boolean;
  removing: boolean;
  arrivalIndex: number;
  imageLayoutId?: string;
  onImagePreview: (item: AttachmentUploadItem) => void;
  onRemove: (item: AttachmentUploadItem) => void;
  reduce: boolean;
  sortable: boolean;
  pageNumber?: number;
  onStep: (item: AttachmentUploadItem, delta: -1 | 1) => void;
}) {
  const copy = useCopy().upload;
  const dragControls = useDragControls();
  const [lifted, setLifted] = useState(false);
  // A drag that ends over its own thumbnail must not open the preview.
  const justDraggedRef = useRef(false);

  const actionState: RowActionState = removing
    ? "removing"
    : uploading
      ? "uploading"
      : uploadComplete
        ? "complete"
        : "idle";
  const arrivalDelay = Math.min(Math.max(arrivalIndex, 0), 5) * 0.055;
  const rowTransition =
    !reduce && arrivalIndex >= 0
      ? {
          ...SPRING_LAYOUT,
          delay: arrivalDelay,
          opacity: {
            duration: 0.16,
            ease: EASE_OUT,
            delay: arrivalDelay,
          },
          layout: SPRING_LAYOUT,
        }
      : { ...ITEM_TRANSITION, layout: reduce ? { duration: 0 } : SPRING_LAYOUT };
  const showUploadProgress = uploading || uploadComplete;

  const startDrag = (event: PointerEvent<HTMLElement>) => {
    if (!sortable || event.button !== 0) return;
    dragControls.start(event);
  };

  const uploadProgress = (
    <motion.span
      role="progressbar"
      aria-label={copy.adding(item.name)}
      className="pointer-events-none absolute inset-0 -z-10 origin-left bg-primary/15"
      initial={{ opacity: 1, scaleX: 0 }}
      animate={{ opacity: 1, scaleX: 1 }}
      exit={reduce ? undefined : { opacity: 0 }}
      transition={{
        duration: reduce ? 0.1 : UPLOAD_PROGRESS_MS / 1000,
        ease: EASE_OUT,
      }}
    />
  );

  return (
    <Reorder.Item
      as="li"
      value={item}
      drag={sortable ? "y" : false}
      dragListener={false}
      dragControls={dragControls}
      dragElastic={0.12}
      onDragStart={() => {
        justDraggedRef.current = true;
        setLifted(true);
      }}
      onDragEnd={() => {
        setLifted(false);
        window.setTimeout(() => {
          justDraggedRef.current = false;
        }, 0);
      }}
      onClickCapture={(event) => {
        if (!justDraggedRef.current) return;
        event.preventDefault();
        event.stopPropagation();
      }}
      initial={
        reduce
          ? { opacity: 0 }
          : arrivalIndex >= 0
            ? { opacity: 0, y: -16 }
            : { opacity: 0, y: 6 }
      }
      animate={{ opacity: 1, y: 0 }}
      exit={reduce ? undefined : { opacity: 0 }}
      transition={rowTransition}
      className={cn(
        "relative isolate flex min-h-16 items-center gap-2 border-b border-border bg-card py-1.5 pl-1 pr-0.5 transition-shadow duration-150",
        lifted &&
          "z-10 border-transparent outline-2 outline-foreground shadow-[5px_5px_0_0_var(--foreground)]",
      )}
    >
      {sortable ? (
        <button
          type="button"
          aria-label={copy.reorderItem(item.name)}
          title={copy.reorder}
          onPointerDown={startDrag}
          onKeyDown={(event) => {
            if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
            event.preventDefault();
            onStep(item, event.key === "ArrowUp" ? -1 : 1);
          }}
          className={cn(
            ICON_BUTTON,
            "w-7 cursor-grab touch-none text-muted-foreground hover:text-foreground active:cursor-grabbing",
            lifted && "cursor-grabbing text-foreground",
          )}
        >
          <GripVertical className="size-4" />
        </button>
      ) : null}

      {pageNumber !== undefined ? (
        <span
          aria-label={copy.page(pageNumber)}
          className="lettering w-7 shrink-0 text-center text-sm tabular-nums text-foreground"
        >
          {pageNumber}
        </span>
      ) : null}

      <div className="relative isolate flex min-w-0 flex-1 items-center gap-3 self-stretch overflow-hidden px-1">
        {item.kind === "image" ? (
          <ImageThumbnail
            item={item}
            layoutId={imageLayoutId}
            onPreview={onImagePreview}
            onDragHandle={startDrag}
            sortable={sortable}
          />
        ) : isPdf(item) ? (
          <PdfThumbnail item={item} onPreview={onImagePreview} />
        ) : (
          <span
            aria-hidden="true"
            className="grid size-7 shrink-0 place-items-center text-muted-foreground"
          >
            <Paperclip className="size-4" />
          </span>
        )}

        <span className="min-w-0 flex-1 truncate text-sm font-medium text-foreground">
          {item.name}
        </span>
        <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
          {formatBytes(item.size)}
        </span>

        {reduce ? (
          showUploadProgress ? (
            uploadProgress
          ) : null
        ) : (
          <AnimatePresence>
            {showUploadProgress ? uploadProgress : null}
          </AnimatePresence>
        )}
      </div>

      <RowAction
        label={item.name}
        onClick={() => onRemove(item)}
        state={actionState}
        reduce={reduce}
      />
    </Reorder.Item>
  );
}

export function AttachmentUpload({
  value: items,
  onValueChange,
  onReorder,
  onFilesAdded,
  onFilesRejected,
  accept,
  multiple,
  maxFiles,
  maxFileSize,
  maxTotalFileSize = Number.POSITIVE_INFINITY,
  title,
  description,
  itemNoun = "files",
  toolbar,
  dropzoneClassName,
}: AttachmentUploadProps) {
  const copy = useCopy().upload;
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const dragDepthRef = useRef(0);
  const ownedUrlsRef = useRef(new Set<string>());
  const lifecycleTimersRef = useRef(
    new Set<ReturnType<typeof setTimeout>>(),
  );
  const reduce = useReducedMotion() ?? false;
  const [dragging, setDragging] = useState(false);
  const [previewItem, setPreviewItem] =
    useState<AttachmentUploadItem | null>(null);
  const [uploadingIds, setUploadingIds] = useState<Set<string>>(
    () => new Set(),
  );
  const [uploadCompleteIds, setUploadCompleteIds] = useState<Set<string>>(
    () => new Set(),
  );
  const [removingIds, setRemovingIds] = useState<Set<string>>(
    () => new Set(),
  );
  const allImages = items.every((item) => item.kind === "image");
  const sortableImages = items.length > 1 && allImages;
  const numbered = itemNoun === "pages" && allImages;

  const commitOrder = onReorder ?? onValueChange;

  const stepItem = useCallback(
    (item: AttachmentUploadItem, delta: -1 | 1) => {
      const sourceIndex = items.findIndex((entry) => entry.id === item.id);
      const targetIndex = sourceIndex + delta;
      if (
        !sortableImages ||
        sourceIndex < 0 ||
        targetIndex < 0 ||
        targetIndex >= items.length
      ) {
        return;
      }
      const next = [...items];
      const [moved] = next.splice(sourceIndex, 1);
      next.splice(targetIndex, 0, moved);
      commitOrder(next);
    },
    [commitOrder, items, sortableImages],
  );

  const itemsRef = useRef(items);
  itemsRef.current = items;

  useEffect(() => {
    const activeUrls = new Set(items.map((item) => item.url));
    for (const url of ownedUrlsRef.current) {
      if (!activeUrls.has(url)) {
        URL.revokeObjectURL(url);
        ownedUrlsRef.current.delete(url);
      }
    }
  }, [items]);

  useEffect(
    () => () => {
      for (const url of ownedUrlsRef.current) URL.revokeObjectURL(url);
      ownedUrlsRef.current.clear();
      for (const timer of lifecycleTimersRef.current) {
        clearTimeout(timer);
      }
      lifecycleTimersRef.current.clear();
    },
    [],
  );

  const maxReached = items.length >= maxFiles;
  const scheduleLifecycle = useCallback(
    (callback: () => void, delay: number) => {
      const timer = setTimeout(() => {
        lifecycleTimersRef.current.delete(timer);
        callback();
      }, delay);
      lifecycleTimersRef.current.add(timer);
    },
    [],
  );

  const addFiles = useCallback(
    (incomingFiles: File[]) => {
      if (incomingFiles.length === 0) return;

      const availableSlots = Math.max(0, maxFiles - items.length);
      if (availableSlots === 0) {
        onFilesRejected?.(incomingFiles, "max-files");
        return;
      }

      const selectedFiles = incomingFiles.slice(
        0,
        multiple ? availableSlots : Math.min(1, availableSlots),
      );
      let remainingSize =
        maxTotalFileSize - items.reduce((total, item) => total + item.size, 0);
      const accepted: File[] = [];
      const oversized: File[] = [];
      for (const file of selectedFiles) {
        if (file.size > maxFileSize || file.size > remainingSize) {
          oversized.push(file);
          continue;
        }
        accepted.push(file);
        remainingSize -= file.size;
      }

      if (oversized.length > 0) onFilesRejected?.(oversized, "too-large");
      if (incomingFiles.length > selectedFiles.length) {
        onFilesRejected?.(incomingFiles.slice(selectedFiles.length), "max-files");
      }

      const added = accepted.map((file, index) => {
        const url = URL.createObjectURL(file);
        ownedUrlsRef.current.add(url);
        return {
          id: `${Date.now()}-${index}-${file.name}`,
          name: file.name,
          kind: inferKind(file),
          size: file.size,
          url,
          file,
        };
      });

      if (added.length === 0) return;
      onValueChange([...items, ...added]);
      const addedIds = added.map((item) => item.id);
      setUploadingIds((current) => new Set([...current, ...addedIds]));
      scheduleLifecycle(
        () => {
          setUploadingIds((current) => {
            const next = new Set(current);
            for (const id of addedIds) next.delete(id);
            return next;
          });
          setUploadCompleteIds(
            (current) => new Set([...current, ...addedIds]),
          );
          scheduleLifecycle(() => {
            setUploadCompleteIds((current) => {
              const next = new Set(current);
              for (const id of addedIds) next.delete(id);
              return next;
            });
          }, UPLOAD_COMPLETE_HOLD_MS);
        },
        reduce ? 140 : UPLOAD_PROGRESS_MS,
      );
      onFilesAdded?.(added, accepted);
    },
    [
      items,
      maxFileSize,
      maxFiles,
      maxTotalFileSize,
      multiple,
      onFilesAdded,
      onFilesRejected,
      onValueChange,
      reduce,
      scheduleLifecycle,
    ],
  );

  const finalizeRemove = useCallback(
    (item: AttachmentUploadItem) => {
      if (ownedUrlsRef.current.delete(item.url)) URL.revokeObjectURL(item.url);
      setPreviewItem((current) =>
        current?.id === item.id ? null : current,
      );
      setUploadingIds((current) => {
        const next = new Set(current);
        next.delete(item.id);
        return next;
      });
      setUploadCompleteIds((current) => {
        const next = new Set(current);
        next.delete(item.id);
        return next;
      });
      onValueChange(itemsRef.current.filter((entry) => entry.id !== item.id));
    },
    [onValueChange],
  );

  const requestRemove = useCallback(
    (item: AttachmentUploadItem) => {
      if (removingIds.has(item.id)) return;

      setRemovingIds((current) => new Set(current).add(item.id));
      scheduleLifecycle(
        () => {
          finalizeRemove(item);
          setRemovingIds((current) => {
            const next = new Set(current);
            next.delete(item.id);
            return next;
          });
        },
        reduce ? 140 : REMOVE_PENDING_MS,
      );
    },
    [
      finalizeRemove,
      reduce,
      removingIds,
      scheduleLifecycle,
    ],
  );

  const resetDrag = useCallback(() => {
    dragDepthRef.current = 0;
    setDragging(false);
  }, []);
  const closePreview = useCallback(() => setPreviewItem(null), []);

  useEffect(() => {
    if (
      previewItem &&
      !items.some((item) => item.id === previewItem.id)
    ) {
      setPreviewItem(null);
    }
  }, [items, previewItem]);

  const uploadOrder = Array.from(uploadingIds);
  const previewLayoutId = previewItem
    ? `attachment-image-${previewItem.id}`
    : undefined;
  const listLabel = numbered
    ? copy.pages(items.length)
    : copy.files(items.length);

  return (
    <LayoutGroup id={inputId}>
      <div className="w-full">
      <input
        ref={inputRef}
        id={inputId}
        type="file"
        aria-label={copy.input}
        accept={accept}
        multiple={multiple}
        disabled={maxReached}
        tabIndex={-1}
        className="sr-only"
        onChange={(event) => {
          addFiles(Array.from(event.currentTarget.files ?? []));
          event.currentTarget.value = "";
        }}
      />

      <button
        type="button"
        disabled={maxReached}
        data-dragging={dragging}
        onClick={() => inputRef.current?.click()}
        onDragEnter={(event) => {
          if (maxReached) return;
          event.preventDefault();
          dragDepthRef.current += 1;
          setDragging(true);
        }}
        onDragOver={(event) => {
          if (maxReached) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = "copy";
          setDragging(true);
        }}
        onDragLeave={(event) => {
          if (maxReached) return;
          event.preventDefault();
          dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
          if (dragDepthRef.current === 0) setDragging(false);
        }}
        onDrop={(event) => {
          if (maxReached) return;
          event.preventDefault();
          resetDrag();
          addFiles(Array.from(event.dataTransfer.files));
        }}
        className={cn(
          "manuscript group relative isolate flex min-h-52 w-full flex-col items-center justify-center border border-foreground/45 bg-background px-6 py-8 text-center outline-none",
          "transition-colors duration-200 hover:border-foreground hover:[--tick:var(--foreground)]",
          "focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
          "data-[dragging=true]:border-primary data-[dragging=true]:[--tick:var(--primary)]",
          "disabled:pointer-events-none disabled:opacity-55",
          dropzoneClassName,
        )}
      >
        <span
          aria-hidden="true"
          className="tone absolute inset-0 -z-10 opacity-0 transition-opacity duration-200 group-data-[dragging=true]:opacity-100"
        />
        <Upload
          aria-hidden="true"
          className="mb-3 size-6 text-foreground transition-transform duration-200 group-data-[dragging=true]:-translate-y-1 group-data-[dragging=true]:text-primary motion-reduce:transition-none"
        />
        <span className="max-w-full break-words text-base font-semibold text-foreground">
          {maxReached ? copy.limitReached : title ?? copy.title}
        </span>
        {maxReached ? null : (
          <span className="mt-0.5 max-w-full break-words text-sm text-muted-foreground">
            {copy.browse}
          </span>
        )}
        <span className="mt-3 max-w-[34ch] break-words text-xs leading-5 text-muted-foreground">
          {maxReached
            ? copy.limitReachedDescription(items.length, maxFiles)
            : description ?? copy.formats}
        </span>
      </button>

      {items.length > 0 ? (
        <section className="mt-5" aria-labelledby={`${inputId}-attachments`}>
          <div className="flex min-h-10 items-end justify-between gap-3 border-b-2 border-foreground pb-2">
            <h3
              id={`${inputId}-attachments`}
              className="text-sm font-semibold text-foreground"
            >
              {listLabel}
            </h3>
            {toolbar}
          </div>

          <Reorder.Group
            as="ul"
            axis="y"
            values={items}
            onReorder={commitOrder}
            className="relative"
          >
            <AnimatePresence initial={uploadOrder.length > 0}>
              {items.map((item, itemIndex) => (
                <AttachmentRow
                  key={item.id}
                  item={item}
                  uploading={uploadingIds.has(item.id)}
                  uploadComplete={uploadCompleteIds.has(item.id)}
                  removing={removingIds.has(item.id)}
                  arrivalIndex={uploadOrder.indexOf(item.id)}
                  imageLayoutId={
                    reduce ? undefined : `attachment-image-${item.id}`
                  }
                  onImagePreview={setPreviewItem}
                  onRemove={requestRemove}
                  reduce={reduce}
                  sortable={sortableImages}
                  pageNumber={numbered ? itemIndex + 1 : undefined}
                  onStep={stepItem}
                />
              ))}
            </AnimatePresence>
          </Reorder.Group>
        </section>
      ) : null}

      <ImagePreviewDialog
        item={previewItem}
        layoutId={reduce ? undefined : previewLayoutId}
        onClose={closePreview}
        reduce={reduce}
      />
      </div>
    </LayoutGroup>
  );
}
