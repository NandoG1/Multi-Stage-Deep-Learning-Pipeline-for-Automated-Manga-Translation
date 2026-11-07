"use client";

import Image from "next/image";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import {
  ChevronLeft,
  ChevronRight,
  Info,
  LoaderCircle,
  Maximize,
  Minimize,
  Pencil,
  Settings2,
  Trash2,
  X,
  ZoomIn,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  MorphPopover,
  MorphPopoverContent,
  MorphPopoverTrigger,
} from "@/components/motion/popover-morph";
import { InlineSlider } from "@/components/motion/range-slider-inline";
import { apiBlobRequest } from "@/lib/api";

export type MangaReaderLabels = {
  page: string;
  of: string;
  next: string;
  previous: string;
  retry: string;
  opening: string;
  pageLoadError: string;
  close: string;
  enterFullscreen: string;
  exitFullscreen: string;
  reader: string;
  displayMode: string;
  singlePage: string;
  continuous: string;
  readingDirection: string;
  rightToLeft: string;
  leftToRight: string;
  pageSizing: string;
  fitHeight: string;
  fitWidth: string;
  zoom: string;
  doublePage: string;
  firstPageOffset: string;
  details: string;
  edit: string;
  delete: string;
};

type ReaderMode = "page" | "continuous";
type ReadingDirection = "rtl" | "ltr";
type FitMode = "height" | "width";

function ReaderControlPopover({
  label,
  children,
  icon,
}: {
  label: string;
  children: ReactNode;
  icon: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <MorphPopover open={open} onOpenChange={setOpen}>
      <MorphPopoverTrigger>
        <Button
          type="button"
          variant="outline"
          size="icon"
          aria-label={label}
          title={label}
          className="size-9 shrink-0 rounded-full"
        >
          {icon}
        </Button>
      </MorphPopoverTrigger>
      <MorphPopoverContent
        side="bottom"
        align="end"
        sideOffset={8}
        className="w-72 rounded-2xl p-3"
      >
        {children}
      </MorphPopoverContent>
    </MorphPopover>
  );
}

export function MangaReader({
  mangaId,
  title,
  pageCount,
  page,
  headers,
  labels,
  onPageChange,
  onClose,
  onDetails,
  onEdit,
  onDelete,
}: {
  mangaId: number;
  title: string;
  pageCount: number | null;
  page: number;
  headers: Record<string, string>;
  labels: MangaReaderLabels;
  onPageChange: (page: number) => void;
  onClose: () => void;
  onDetails: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const totalPages = Math.max(1, pageCount ?? 1);
  const stageRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const viewportRef = useRef<HTMLDivElement>(null);
  const loadedRef = useRef(new Map<number, string>());
  const pendingRef = useRef(new Set<number>());
  const mountedRef = useRef(true);
  const touchStartXRef = useRef<number | null>(null);
  const activePageRef = useRef(page);
  const continuousTargetRef = useRef<number | null>(null);
  const [mode, setMode] = useState<ReaderMode>("page");
  const [direction, setDirection] = useState<ReadingDirection>("rtl");
  const [fit, setFit] = useState<FitMode>("height");
  const [zoom, setZoom] = useState(100);
  const [doublePage, setDoublePage] = useState(false);
  const [firstPageOffset, setFirstPageOffset] = useState(true);
  const [fullscreen, setFullscreen] = useState(false);
  const [fullscreenError, setFullscreenError] = useState("");
  const [imageUrls, setImageUrls] = useState<Record<number, string>>({});
  const [loadingPages, setLoadingPages] = useState<Set<number>>(new Set());
  const [pageErrors, setPageErrors] = useState<Record<number, string>>({});
  const [draftPage, setDraftPage] = useState(page);
  const [viewportSize, setViewportSize] = useState({ width: 0, height: 0 });
  const [pageRatios, setPageRatios] = useState<Record<number, number>>({});

  const setLoading = useCallback((pageNumber: number, loading: boolean) => {
    setLoadingPages((current) => {
      const next = new Set(current);
      if (loading) next.add(pageNumber);
      else next.delete(pageNumber);
      return next;
    });
  }, []);

  const loadPage = useCallback(
    async (pageNumber: number) => {
      if (
        pageNumber < 1 ||
        pageNumber > totalPages ||
        loadedRef.current.has(pageNumber) ||
        pendingRef.current.has(pageNumber)
      ) {
        return;
      }

      pendingRef.current.add(pageNumber);
      setLoading(pageNumber, true);
      setPageErrors((current) => {
        if (!(pageNumber in current)) return current;
        const next = { ...current };
        delete next[pageNumber];
        return next;
      });
      try {
        const blob = await apiBlobRequest(
          `/kai/manga/page/${mangaId}/${pageNumber}`,
          { headers },
        );
        if (!mountedRef.current) return;
        const url = URL.createObjectURL(blob);
        loadedRef.current.set(pageNumber, url);
        setImageUrls((current) => ({ ...current, [pageNumber]: url }));
      } catch (requestError) {
        if (mountedRef.current) {
          setPageErrors((current) => ({
            ...current,
            [pageNumber]:
              requestError instanceof Error
                ? requestError.message
                : labels.pageLoadError,
          }));
        }
      } finally {
        pendingRef.current.delete(pageNumber);
        if (mountedRef.current) setLoading(pageNumber, false);
      }
    },
    [headers, labels.pageLoadError, mangaId, setLoading, totalPages],
  );

  useEffect(() => {
    void loadPage(page);
  }, [loadPage, page]);

  useEffect(() => {
    if (mode !== "continuous" || !scrollRef.current) return;
    const container = scrollRef.current;
    const observer = new IntersectionObserver(
      (entries) => {
        let current: IntersectionObserverEntry | undefined;
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          const pageNumber = Number(
            (entry.target as HTMLElement).dataset.readerPage,
          );
          void loadPage(pageNumber);
          if (!current || entry.intersectionRatio > current.intersectionRatio) {
            current = entry;
          }
        }
        if (!current || current.intersectionRatio < 0.45) return;
        const nextPage = Number(
          (current.target as HTMLElement).dataset.readerPage,
        );
        if (nextPage !== activePageRef.current) {
          activePageRef.current = nextPage;
          setDraftPage(nextPage);
          onPageChange(nextPage);
        }
      },
      {
        root: container,
        rootMargin: "100% 0px 100% 0px",
        threshold: [0.1, 0.45, 0.75],
      },
    );
    container
      .querySelectorAll<HTMLElement>("[data-reader-page]")
      .forEach((element) => observer.observe(element));
    return () => observer.disconnect();
  }, [loadPage, mode, onPageChange, totalPages]);

  useEffect(() => {
    if (mode !== "continuous") return;
    const frame = requestAnimationFrame(() => {
      const targetPage = continuousTargetRef.current;
      if (targetPage === null) return;
      continuousTargetRef.current = null;
      scrollRef.current
        ?.querySelector<HTMLElement>(`[data-reader-page="${targetPage}"]`)
        ?.scrollIntoView({ block: "start" });
    });
    return () => cancelAnimationFrame(frame);
  }, [mode]);

  useEffect(() => {
    mountedRef.current = true;
    const stage = stageRef.current;
    const loadedUrls = loadedRef.current;
    return () => {
      mountedRef.current = false;
      if (
        document.fullscreenElement &&
        stage &&
        document.fullscreenElement === stage
      ) {
        void document.exitFullscreen().catch(() => undefined);
      }
      for (const url of loadedUrls.values()) URL.revokeObjectURL(url);
      loadedUrls.clear();
    };
  }, []);

  useEffect(() => {
    const syncFullscreen = () => {
      setFullscreen(document.fullscreenElement === stageRef.current);
    };
    document.addEventListener("fullscreenchange", syncFullscreen);
    return () => document.removeEventListener("fullscreenchange", syncFullscreen);
  }, []);

  useEffect(() => {
    const viewport = viewportRef.current;
    if (!viewport) return;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      setViewportSize({
        width: entry.contentRect.width,
        height: entry.contentRect.height,
      });
    });
    observer.observe(viewport);
    return () => observer.disconnect();
  }, [mode]);

  const navigateTo = useCallback(
    (nextPage: number) => {
      const boundedPage = Math.max(1, Math.min(totalPages, nextPage));
      activePageRef.current = boundedPage;
      setDraftPage(boundedPage);
      onPageChange(boundedPage);
      if (mode === "continuous") {
        scrollRef.current
          ?.querySelector<HTMLElement>(
            `[data-reader-page="${boundedPage}"]`,
          )
          ?.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    },
    [mode, onPageChange, totalPages],
  );

  const turnPage = useCallback(
    (delta: -1 | 1) => {
      if (!doublePage || mode === "continuous") {
        navigateTo(page + delta);
        return;
      }
      if (firstPageOffset && page === 1 && delta === 1) {
        navigateTo(2);
        return;
      }
      if (firstPageOffset && page === 2 && delta === -1) {
        navigateTo(1);
        return;
      }
      const spreadStart = firstPageOffset
        ? 2 + Math.floor((Math.max(2, page) - 2) / 2) * 2
        : 1 + Math.floor((page - 1) / 2) * 2;
      navigateTo(spreadStart + delta * 2);
    },
    [doublePage, firstPageOffset, mode, navigateTo, page],
  );

  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => {
      if (
        event.target instanceof HTMLElement &&
        event.target.closest("input, select, textarea, [contenteditable='true']")
      ) {
        return;
      }
      const nextKey = direction === "rtl" ? "ArrowLeft" : "ArrowRight";
      const previousKey = direction === "rtl" ? "ArrowRight" : "ArrowLeft";
      if (event.key === nextKey && page < totalPages) {
        event.preventDefault();
        turnPage(1);
      } else if (event.key === previousKey && page > 1) {
        event.preventDefault();
        turnPage(-1);
      } else if (event.key === "Escape" && fullscreen) {
        void document.exitFullscreen().catch(() => undefined);
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [direction, fullscreen, page, totalPages, turnPage]);

  const toggleFullscreen = async () => {
    const stage = stageRef.current;
    if (!stage) return;
    setFullscreenError("");
    try {
      if (document.fullscreenElement === stage) {
        await document.exitFullscreen();
      } else {
        await stage.requestFullscreen();
      }
    } catch (requestError) {
      setFullscreenError(
        requestError instanceof Error
          ? requestError.message
          : labels.enterFullscreen,
      );
    }
  };

  useEffect(() => {
    const preventCasualSave = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
      }
    };
    window.addEventListener("keydown", preventCasualSave);
    return () => window.removeEventListener("keydown", preventCasualSave);
  }, []);

  const retryPage = (pageNumber: number) => {
    loadedRef.current.delete(pageNumber);
    setPageErrors((current) => {
      const next = { ...current };
      delete next[pageNumber];
      return next;
    });
    void loadPage(pageNumber);
  };

  const pageImage = (
    pageNumber: number,
    className: string,
    imageStyle?: CSSProperties,
  ) => {
    const src = imageUrls[pageNumber];
    if (src) {
      return (
        <div className="relative shrink-0 select-none" style={imageStyle}>
          <Image
            src={src}
            alt={`${title}, ${labels.page} ${pageNumber}`}
            width={1200}
            height={1800}
            unoptimized
            draggable={false}
            onDragStart={(event) => event.preventDefault()}
            onLoad={(event) => {
              const { naturalWidth, naturalHeight } = event.currentTarget;
              if (!naturalWidth || !naturalHeight) return;
              const ratio = naturalWidth / naturalHeight;
              setPageRatios((current) =>
                current[pageNumber] === ratio
                  ? current
                  : { ...current, [pageNumber]: ratio },
              );
            }}
            className={`size-full select-none object-contain ${className}`}
          />
        </div>
      );
    }
    if (pageErrors[pageNumber]) {
      return (
        <div className="flex min-h-48 flex-col items-center justify-center gap-3 p-5 text-center">
          <p role="alert" className="max-w-md text-sm text-destructive">
            {pageErrors[pageNumber]}
          </p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="rounded-full"
            onClick={() => retryPage(pageNumber)}
          >
            {labels.retry}
          </Button>
        </div>
      );
    }
    return loadingPages.has(pageNumber) ? (
      <div className="flex min-h-48 items-center justify-center text-sm text-white/70">
        <LoaderCircle className="mr-2 size-4 animate-spin" />
        {labels.opening}
      </div>
    ) : (
      <div className="min-h-48" aria-hidden="true" />
    );
  };

  const usableWidth = Math.max(1, viewportSize.width - 32);
  const usableHeight = Math.max(1, viewportSize.height - 32);
  const visiblePages = useMemo(() => {
    if (!doublePage || mode === "continuous") return [page];
    if (firstPageOffset && page === 1) return [1];
    const start = firstPageOffset
      ? 2 + Math.floor((Math.max(2, page) - 2) / 2) * 2
      : 1 + Math.floor((page - 1) / 2) * 2;
    return start + 1 <= totalPages ? [start, start + 1] : [start];
  }, [doublePage, firstPageOffset, mode, page, totalPages]);
  const sliderPage = direction === "rtl" ? totalPages - draftPage + 1 : draftPage;
  const setSliderPage = (value: number) => {
    const nextPage = direction === "rtl" ? totalPages - value + 1 : value;
    setDraftPage(nextPage);
    navigateTo(nextPage);
  };
  const getPageSize = (pageNumber: number, spreadWidth = usableWidth) => {
    const ratio = pageRatios[pageNumber] ?? 2 / 3;
    const pagesInSpread = doublePage && mode === "page" ? 2 : 1;
    const availablePageWidth =
      mode === "continuous" ? Math.max(1, spreadWidth - 48) : spreadWidth;
    const width = fit === "width"
      ? Math.max(1, (availablePageWidth / pagesInSpread) * (zoom / 100))
      : Math.max(1, usableHeight * (zoom / 100) * ratio);
    const height = fit === "width"
      ? width / ratio
      : Math.max(1, usableHeight * (zoom / 100));
    return { width, height };
  };
  const changeFromPhysicalSide = (side: "left" | "right") => {
    const progressionDelta =
      side === "left"
        ? direction === "rtl" ? 1 : -1
        : direction === "rtl" ? -1 : 1;
    turnPage(progressionDelta);
  };

  useEffect(() => {
    if (mode !== "page" || !doublePage) return;
    for (const pageNumber of visiblePages) void loadPage(pageNumber);
  }, [doublePage, loadPage, mode, visiblePages]);

  return (
    <div
      ref={stageRef}
      className={`flex min-h-0 flex-1 flex-col gap-2 overflow-hidden rounded-2xl bg-background ${
        fullscreen
          ? "fixed inset-0 z-[200] h-screen w-screen p-3 sm:p-5"
          : ""
      }`}
    >
      <header className="flex shrink-0 items-center justify-between gap-3 rounded-2xl bg-muted/60 px-3 py-2">
        <p className="min-w-0 flex-1 truncate text-sm font-medium">{title}</p>
        <div className="flex shrink-0 items-center gap-1.5">
          <div className="flex items-center gap-0.5 border-r border-border/70 pr-1.5">
            <Button type="button" variant="ghost" size="icon" aria-label={labels.details} title={labels.details} className="size-8 rounded-full" onClick={onDetails}>
              <Info className="size-4" />
            </Button>
            <Button type="button" variant="ghost" size="icon" aria-label={labels.edit} title={labels.edit} className="size-8 rounded-full" onClick={onEdit}>
              <Pencil className="size-4" />
            </Button>
            <Button type="button" variant="ghost" size="icon" aria-label={labels.delete} title={labels.delete} className="size-8 rounded-full text-destructive hover:bg-destructive/10 hover:text-destructive" onClick={onDelete}>
              <Trash2 className="size-4" />
            </Button>
          </div>
          <ReaderControlPopover label={labels.displayMode} icon={<Settings2 />}>
            <div className="space-y-3.5">
              <ControlGroup label={labels.displayMode}>
                <ControlOption
                  label={labels.singlePage}
                  selected={mode === "page" && !doublePage}
                  onClick={() => { setMode("page"); setDoublePage(false); }}
                />
                <ControlOption
                  label={labels.doublePage}
                  selected={mode === "page" && doublePage}
                  onClick={() => { setMode("page"); setDoublePage(true); }}
                />
                <ControlOption
                  label={labels.continuous}
                  selected={mode === "continuous"}
                  onClick={() => {
                    continuousTargetRef.current = page;
                    setDoublePage(false);
                    setMode("continuous");
                  }}
                />
              </ControlGroup>
              {mode !== "continuous" && (
                <ControlGroup label={labels.readingDirection}>
                  <ControlOption
                    label={labels.rightToLeft}
                    selected={direction === "rtl"}
                    onClick={() => setDirection("rtl")}
                  />
                  <ControlOption
                    label={labels.leftToRight}
                    selected={direction === "ltr"}
                    onClick={() => setDirection("ltr")}
                  />
                </ControlGroup>
              )}
              <ControlGroup label={labels.pageSizing}>
                <ControlOption
                  label={labels.fitHeight}
                  selected={fit === "height"}
                  onClick={() => setFit("height")}
                />
                <ControlOption
                  label={labels.fitWidth}
                  selected={fit === "width"}
                  onClick={() => setFit("width")}
                />
              </ControlGroup>
              {mode === "page" && doublePage && (
                <ControlGroup label={labels.firstPageOffset}>
                  <ControlOption
                    label={labels.firstPageOffset}
                    selected={firstPageOffset}
                    onClick={() => setFirstPageOffset((current) => !current)}
                  />
                </ControlGroup>
              )}
            </div>
          </ReaderControlPopover>
          <ReaderControlPopover label={labels.zoom} icon={<ZoomIn />}>
            <InlineSlider
              label={labels.zoom}
              aria-label={labels.zoom}
              value={zoom}
              min={50}
              max={200}
              step={10}
              format={(value) => `${value}%`}
              onValueChange={setZoom}
            />
          </ReaderControlPopover>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={fullscreen ? labels.exitFullscreen : labels.enterFullscreen}
            title={fullscreen ? labels.exitFullscreen : labels.enterFullscreen}
            className="size-9 rounded-full"
            onClick={() => void toggleFullscreen()}
          >
            {fullscreen ? <Minimize /> : <Maximize />}
          </Button>
          {fullscreen && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label={labels.close}
              title={labels.close}
              className="size-9 rounded-full"
              onClick={onClose}
            >
              <X />
            </Button>
          )}
        </div>
      </header>

      {fullscreenError && (
        <p role="alert" className="shrink-0 text-xs text-destructive">
          {fullscreenError}
        </p>
      )}

      {mode === "page" ? (
        <div
          ref={viewportRef}
          className="group relative flex min-h-0 flex-1 touch-pan-y items-center justify-center overflow-auto rounded-2xl bg-neutral-950 p-2 sm:p-4"
          onContextMenu={(event) => {
            if ((event.target as Element).closest("img")) event.preventDefault();
          }}
          onTouchStart={(event) => {
            touchStartXRef.current = event.touches[0]?.clientX ?? null;
          }}
          onTouchEnd={(event) => {
            if (
              event.target instanceof Element &&
              event.target.closest("button, select, input")
            ) {
              touchStartXRef.current = null;
              return;
            }
            const startX = touchStartXRef.current;
            const endX = event.changedTouches[0]?.clientX;
            touchStartXRef.current = null;
            if (startX === null || endX === undefined || Math.abs(endX - startX) < 50) return;
            const swipedLeft = endX < startX;
            const nextPage = direction === "rtl" ? swipedLeft : !swipedLeft;
            turnPage(nextPage ? 1 : -1);
          }}
        >
          <div
            className={`flex min-h-full min-w-full w-max items-center justify-center gap-1 ${
              direction === "rtl" ? "flex-row-reverse" : ""
            }`}
            style={{ justifyContent: "safe center", alignItems: "safe center" }}
          >
            {visiblePages.map((pageNumber) => (
              <div key={pageNumber} className="flex shrink-0 justify-center overflow-visible" style={getPageSize(pageNumber)}>
                {pageImage(pageNumber, "size-full", { width: "100%", height: "100%" })}
              </div>
            ))}
          </div>
          <button
            type="button"
            aria-label={labels.previous}
            disabled={direction === "rtl" ? page >= totalPages : page <= 1}
            onClick={() => changeFromPhysicalSide("left")}
            className="absolute inset-y-0 left-0 flex w-[22%] items-center justify-start pl-3 text-white/0 transition-colors hover:bg-white/5 hover:text-white/80 focus-visible:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-white/70 disabled:pointer-events-none sm:pl-6"
          >
            <ChevronLeft className="size-8 drop-shadow" />
          </button>
          <button
            type="button"
            aria-label={labels.next}
            disabled={direction === "rtl" ? page <= 1 : page >= totalPages}
            onClick={() => changeFromPhysicalSide("right")}
            className="absolute inset-y-0 right-0 flex w-[22%] items-center justify-end pr-3 text-white/0 transition-colors hover:bg-white/5 hover:text-white/80 focus-visible:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-white/70 disabled:pointer-events-none sm:pr-6"
          >
            <ChevronRight className="size-8 drop-shadow" />
          </button>
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 overflow-hidden rounded-2xl bg-neutral-950">
          <aside className="flex w-14 shrink-0 border-r border-white/10 bg-neutral-900/60 p-1.5">
            <InlineSlider
              label={labels.page}
              aria-label={labels.page}
              orientation="vertical"
              reverse={direction === "rtl"}
              value={page}
              min={1}
              max={totalPages}
              step={1}
              format={(value) => `${Math.round(value)} / ${totalPages}`}
              onValueChange={navigateTo}
              className="min-h-0"
            />
          </aside>
          <div
            ref={(element) => {
              scrollRef.current = element;
              viewportRef.current = element;
            }}
            className="min-h-0 min-w-0 flex-1 overflow-auto"
            onContextMenu={(event) => {
              if ((event.target as Element).closest("img")) event.preventDefault();
            }}
          >
            <div className="mx-auto flex w-full max-w-5xl flex-col items-center">
              {Array.from({ length: totalPages }, (_, index) => {
                const pageNumber = index + 1;
                return (
                  <section
                    key={pageNumber}
                    data-reader-page={pageNumber}
                    aria-label={`${labels.page} ${pageNumber}`}
                    className="flex scroll-mt-2 justify-center overflow-visible border-b border-white/5"
                    style={{
                      width: Math.max(usableWidth - 48, getPageSize(pageNumber).width),
                      minHeight: Math.max(
                        Math.max(1, viewportSize.height - 32),
                        getPageSize(pageNumber).height,
                      ),
                    }}
                  >
                    {pageImage(pageNumber, "size-full", getPageSize(pageNumber))}
                  </section>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {mode === "page" && (
        <footer className="flex shrink-0 items-center gap-2 rounded-2xl bg-muted/60 p-2">
          <Button
            type="button"
            variant="outline"
            size="icon"
            aria-label={labels.previous}
            disabled={direction === "rtl" ? page >= totalPages : page <= 1}
            className="size-9 shrink-0 rounded-full"
            onClick={() => changeFromPhysicalSide("left")}
          >
            <ChevronLeft />
          </Button>
          <div className="min-w-0 flex-1">
            <InlineSlider
              label={labels.page}
              aria-label={labels.page}
              value={sliderPage}
              min={1}
              max={totalPages}
              step={1}
              format={(value) => `${Math.round(value)} / ${totalPages}`}
              onValueChange={setSliderPage}
            />
          </div>
          <Button
            type="button"
            variant="outline"
            size="icon"
            aria-label={labels.next}
            disabled={direction === "rtl" ? page <= 1 : page >= totalPages}
            className="size-9 shrink-0 rounded-full"
            onClick={() => changeFromPhysicalSide("right")}
          >
            <ChevronRight />
          </Button>
        </footer>
      )}
    </div>
  );
}

function ControlGroup({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="space-y-1">
    <p className="px-2 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{label}</p>
      <div className="space-y-0.5 rounded-xl border border-border/70 bg-card p-1">{children}</div>
    </div>
  );
}

function ControlOption({
  label,
  selected,
  onClick,
}: {
  label: string;
  selected: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      className={`flex w-full items-center justify-between rounded-xl px-2.5 py-2 text-left text-sm transition-colors hover:bg-muted ${
        selected ? "bg-muted font-medium text-foreground" : "text-muted-foreground"
      }`}
      onClick={onClick}
    >
      {label}
      {selected && <span className="size-2 rounded-full bg-primary" />}
    </button>
  );
}
