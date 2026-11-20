"use client";

import Image from "next/image";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import {
  ChevronLeft,
  ChevronRight,
  Info,
  LoaderCircle,
  Maximize,
  Minimize,
  MoreHorizontal,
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
import { Tabs, TabsList, TabsTrigger } from "@/components/motion/tabs";
import { useLanguage } from "@/components/language-provider";
import { localizeError, type Copy } from "@/lib/translate-copy";
import { cn } from "@/lib/utils";

/** The reader's words; they live in translate-copy.ts with the rest. */
export type MangaReaderLabels = Copy["reader"];

type ReaderMode = "page" | "continuous";
type ReadingDirection = "rtl" | "ltr";
type FitMode = "height" | "width";
type Side = "left" | "right";
type SettingsTab = "general" | "filter";
type BlendMode = "normal" | "multiply" | "screen" | "overlay" | "lighten" | "darken";

/** How the pages are recoloured. Nothing here touches the stored manga. */
type PageFilter = {
  customBrightness: boolean;
  /** Percent; 100 leaves the page as it is. */
  brightness: number;
  grayscale: boolean;
  inverted: boolean;
  colorFilter: boolean;
  red: number;
  green: number;
  blue: number;
  /** Percent of the colour laid over the page. */
  intensity: number;
  blend: BlendMode;
};

// The colour starts as a warm tint, the usual choice for reading at night.
// Every number sits on one of its slider's snap stops.
const DEFAULT_FILTER: PageFilter = {
  customBrightness: false,
  brightness: 100,
  grayscale: false,
  inverted: false,
  colorFilter: false,
  red: 255,
  green: 170,
  blue: 85,
  intensity: 30,
  blend: "normal",
};

const BLEND_MODES = [
  { value: "normal", label: "blendNormal" },
  { value: "multiply", label: "blendMultiply" },
  { value: "screen", label: "blendScreen" },
  { value: "overlay", label: "blendOverlay" },
  { value: "lighten", label: "blendLighten" },
  { value: "darken", label: "blendDarken" },
] as const satisfies readonly { value: BlendMode; label: keyof MangaReaderLabels }[];

const COLOR_CHANNELS = ["red", "green", "blue"] as const;

/** Share of the page area on each side that turns the page when clicked. */
const EDGE_ZONE = 0.22;
const MIN_ZOOM = 50;
const MAX_ZOOM = 200;
/** Pointer travel (px) after which a press counts as a pan, not a click. */
const PAN_THRESHOLD = 4;
/** Distance (px) one press of the up or down arrow scrolls the pages. */
const KEY_SCROLL_STEP = 120;
/** Distance (px) per repeat while an arrow is held; smaller, as repeats come fast. */
const KEY_SCROLL_REPEAT = 40;

/** Phones read a portrait page best at full width. */
function initialFit(): FitMode {
  return typeof window !== "undefined" &&
    window.matchMedia("(max-width: 639px)").matches
    ? "width"
    : "height";
}

function ReaderControlPopover({
  label,
  children,
  icon,
  contentClassName = "w-72 p-3",
}: {
  label: string;
  children: ReactNode | ((close: () => void) => ReactNode);
  icon: ReactNode;
  contentClassName?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <MorphPopover open={open} onOpenChange={setOpen}>
      <MorphPopoverTrigger>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label={label}
          title={label}
          className="shrink-0"
        >
          {icon}
        </Button>
      </MorphPopoverTrigger>
      <MorphPopoverContent
        side="bottom"
        align="end"
        sideOffset={8}
        className={contentClassName}
      >
        {typeof children === "function" ? children(() => setOpen(false)) : children}
      </MorphPopoverContent>
    </MorphPopover>
  );
}

export function MangaReader({
  title,
  pageCount,
  page,
  loadPageImage,
  labels,
  onPageChange,
  onClose,
  onDetails,
  onEdit,
  onDelete,
  keyboardScope = "global",
  className,
}: {
  title: string;
  pageCount: number | null;
  page: number;
  /** Returns the image for one page. Keep it stable (useCallback). */
  loadPageImage: (pageNumber: number) => Promise<Blob>;
  labels: MangaReaderLabels;
  onPageChange: (page: number) => void;
  /** Shows a close button in the toolbar when provided. */
  onClose?: () => void;
  onDetails?: () => void;
  onEdit?: () => void;
  onDelete?: () => void;
  /**
   * "global" listens to arrow keys anywhere (the reader owns the screen, as in
   * a modal). "focus" only listens while focus is inside the reader, for a
   * reader embedded in a page.
   */
  keyboardScope?: "global" | "focus";
  className?: string;
}) {
  const { language } = useLanguage();
  const totalPages = Math.max(1, pageCount ?? 1);
  const stageRef = useRef<HTMLDivElement>(null);
  const pageFrameRef = useRef<HTMLDivElement>(null);
  // State instead of a ref: the scroll area remounts when the in-page
  // fullscreen fallback moves the reader into a portal, and the observers
  // below must follow the new node.
  const [viewport, setViewport] = useState<HTMLDivElement | null>(null);
  const loadedRef = useRef(new Map<number, string>());
  const pendingRef = useRef(new Set<number>());
  const mountedRef = useRef(true);
  const touchStartXRef = useRef<number | null>(null);
  const activePageRef = useRef(page);
  const continuousTargetRef = useRef<number | null>(null);
  const navigationLockRef = useRef(false);
  const zoomRef = useRef(100);
  // Where to keep the view after a zoom: a point of the content (as a share
  // of the scroll size) and where it sat in the view.
  const zoomAnchorRef = useRef<{ rx: number; ry: number; ox: number; oy: number } | null>(null);
  const panRef = useRef<{
    id: number;
    x: number;
    y: number;
    left: number;
    top: number;
    moved: boolean;
  } | null>(null);
  const suppressClickRef = useRef(false);
  const pinchedRef = useRef(false);
  // Where the current page sat in the view before the page spacing changed.
  const gapAnchorRef = useRef<{ page: number; offset: number } | null>(null);
  const [mode, setMode] = useState<ReaderMode>("page");
  const [direction, setDirection] = useState<ReadingDirection>("rtl");
  const [fit, setFit] = useState<FitMode>(initialFit);
  const [zoom, setZoom] = useState(100);
  const [doublePage, setDoublePage] = useState(false);
  const [firstPageOffset, setFirstPageOffset] = useState(true);
  const [pageGap, setPageGap] = useState(true);
  const [settingsTab, setSettingsTab] = useState<SettingsTab>("general");
  const [filter, setFilter] = useState<PageFilter>(DEFAULT_FILTER);
  const [nativeFullscreen, setNativeFullscreen] = useState(false);
  // Fallback for browsers without element fullscreen (iPhone Safari): the
  // reader covers the viewport from a portal instead.
  const [pseudoFullscreen, setPseudoFullscreen] = useState(false);
  const fullscreen = nativeFullscreen || pseudoFullscreen;
  const [imageUrls, setImageUrls] = useState<Record<number, string>>({});
  const [loadingPages, setLoadingPages] = useState<Set<number>>(new Set());
  const [pageErrors, setPageErrors] = useState<Record<number, string>>({});
  const [draftPage, setDraftPage] = useState(page);
  const [viewportSize, setViewportSize] = useState({ width: 0, height: 0 });
  const [pageRatios, setPageRatios] = useState<Record<number, number>>({});
  const [hoverSide, setHoverSide] = useState<Side | null>(null);
  const [panning, setPanning] = useState(false);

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
        const blob = await loadPageImage(pageNumber);
        if (!mountedRef.current) return;
        const url = URL.createObjectURL(blob);
        loadedRef.current.set(pageNumber, url);
        setImageUrls((current) => ({ ...current, [pageNumber]: url }));
      } catch (requestError) {
        if (mountedRef.current) {
          setPageErrors((current) => ({
            ...current,
            [pageNumber]: localizeError(
              requestError,
              language,
              labels.pageLoadError,
            ),
          }));
        }
      } finally {
        pendingRef.current.delete(pageNumber);
        if (mountedRef.current) setLoading(pageNumber, false);
      }
    },
    [labels.pageLoadError, language, loadPageImage, setLoading, totalPages],
  );

  // Load the current page, then the next one so turning feels instant.
  useEffect(() => {
    void loadPage(page).then(() => loadPage(page + 1));
  }, [loadPage, page]);

  /** Scrolls only the reader, never the page around it. */
  const scrollToPage = useCallback(
    (pageNumber: number, behavior: ScrollBehavior) => {
      if (!viewport) return;
      const section = viewport.querySelector<HTMLElement>(
        `[data-reader-page="${pageNumber}"]`,
      );
      if (!section) return;
      const top =
        section.getBoundingClientRect().top -
        viewport.getBoundingClientRect().top +
        viewport.scrollTop;
      const reachableTop = Math.min(top, viewport.scrollHeight - viewport.clientHeight);
      if (Math.abs(reachableTop - viewport.scrollTop) < 1) return;
      // Keep scroll tracking from overwriting the chosen page mid-scroll.
      navigationLockRef.current = true;
      viewport.scrollTo({ top, behavior });
    },
    [viewport],
  );

  // Continuous mode: load pages as they come near, and treat the page under
  // the upper third of the view as the current one. Zoomed out, several short
  // pages fit at once, so how much of a page is visible can't decide it.
  useEffect(() => {
    if (mode !== "continuous" || !viewport) return;
    const sections = Array.from(
      viewport.querySelectorAll<HTMLElement>("[data-reader-page]"),
    );
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          void loadPage(Number((entry.target as HTMLElement).dataset.readerPage));
        }
      },
      { root: viewport, rootMargin: "100% 0px 100% 0px" },
    );
    sections.forEach((element) => observer.observe(element));

    let frame = 0;
    let settleTimer = 0;
    const track = () => {
      frame = 0;
      // A jump from the slider or buttons owns the page until it settles.
      if (navigationLockRef.current) return;
      const atBottom =
        viewport.scrollTop + viewport.clientHeight >= viewport.scrollHeight - 2;
      const line = viewport.getBoundingClientRect().top + viewport.clientHeight * 0.3;
      let current = sections[0];
      if (atBottom) {
        current = sections[sections.length - 1];
      } else {
        for (const section of sections) {
          if (section.getBoundingClientRect().top > line) break;
          current = section;
        }
      }
      const nextPage = Number(current?.dataset.readerPage);
      if (nextPage && nextPage !== activePageRef.current) {
        activePageRef.current = nextPage;
        setDraftPage(nextPage);
        onPageChange(nextPage);
      }
    };
    const onScroll = () => {
      if (!frame) frame = requestAnimationFrame(track);
      window.clearTimeout(settleTimer);
      settleTimer = window.setTimeout(() => {
        navigationLockRef.current = false;
      }, 150);
    };
    viewport.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      observer.disconnect();
      viewport.removeEventListener("scroll", onScroll);
      cancelAnimationFrame(frame);
      window.clearTimeout(settleTimer);
    };
  }, [loadPage, mode, onPageChange, totalPages, viewport]);

  // After switching to continuous mode (or remounting the scroll area), jump
  // back to the page that was open.
  useEffect(() => {
    if (mode !== "continuous" || !viewport) return;
    const frame = requestAnimationFrame(() => {
      const targetPage = continuousTargetRef.current;
      if (targetPage === null) return;
      continuousTargetRef.current = null;
      scrollToPage(targetPage, "auto");
    });
    return () => cancelAnimationFrame(frame);
  }, [mode, scrollToPage, viewport]);

  useEffect(() => {
    mountedRef.current = true;
    const loadedUrls = loadedRef.current;
    return () => {
      mountedRef.current = false;
      const fullscreenElement = document.fullscreenElement;
      if (
        fullscreenElement instanceof HTMLElement &&
        fullscreenElement.dataset.mangaReader !== undefined
      ) {
        void document.exitFullscreen().catch(() => undefined);
      }
      for (const url of loadedUrls.values()) URL.revokeObjectURL(url);
      loadedUrls.clear();
    };
  }, []);

  useEffect(() => {
    const syncFullscreen = () => {
      setNativeFullscreen(
        Boolean(stageRef.current) &&
          document.fullscreenElement === stageRef.current,
      );
    };
    document.addEventListener("fullscreenchange", syncFullscreen);
    return () => document.removeEventListener("fullscreenchange", syncFullscreen);
  }, []);

  // The in-page fallback locks the page behind it and closes on Escape. The
  // capture listener runs before a surrounding modal's own Escape handler.
  useEffect(() => {
    if (!pseudoFullscreen) return;
    const root = document.documentElement;
    const previousOverflow = root.style.overflow;
    root.style.overflow = "hidden";
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopImmediatePropagation();
      continuousTargetRef.current = activePageRef.current;
      setPseudoFullscreen(false);
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => {
      window.removeEventListener("keydown", onKeyDown, true);
      root.style.overflow = previousOverflow;
    };
  }, [pseudoFullscreen]);

  useEffect(() => {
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
  }, [viewport]);

  // A new page starts at its top (and at its right edge when reading right to left).
  useEffect(() => {
    if (mode !== "page" || !viewport) return;
    viewport.scrollTo({
      top: 0,
      left: direction === "rtl" ? viewport.scrollWidth : 0,
    });
  }, [direction, mode, page, viewport]);

  const pageOffsetInView = useCallback(
    (pageNumber: number) => {
      const section = viewport?.querySelector<HTMLElement>(
        `[data-reader-page="${pageNumber}"]`,
      );
      if (!viewport || !section) return null;
      return section.getBoundingClientRect().top - viewport.getBoundingClientRect().top;
    },
    [viewport],
  );

  const changePageGap = (next: boolean) => {
    if (next === pageGap) return;
    const offset = pageOffsetInView(page);
    gapAnchorRef.current = offset === null ? null : { page, offset };
    setPageGap(next);
  };

  // Adding or removing the gaps moves every later page; scroll so the page
  // being read stays exactly where it was.
  useLayoutEffect(() => {
    const anchor = gapAnchorRef.current;
    if (!anchor || !viewport) return;
    gapAnchorRef.current = null;
    const offset = pageOffsetInView(anchor.page);
    if (offset !== null) viewport.scrollTop += offset - anchor.offset;
  }, [pageGap, pageOffsetInView, viewport]);

  /**
   * Zooms while keeping one point still: the given screen point (cursor or
   * pinch centre), or the middle of the view.
   */
  const changeZoom = useCallback(
    (value: number, anchor?: { x: number; y: number }) => {
      const next = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, value));
      if (Math.abs(next - zoomRef.current) < 0.01) return;
      if (viewport) {
        const rect = viewport.getBoundingClientRect();
        const ox = anchor ? anchor.x - rect.left : viewport.clientWidth / 2;
        const oy = anchor ? anchor.y - rect.top : viewport.clientHeight / 2;
        zoomAnchorRef.current = {
          rx: (viewport.scrollLeft + ox) / Math.max(1, viewport.scrollWidth),
          ry: (viewport.scrollTop + oy) / Math.max(1, viewport.scrollHeight),
          ox,
          oy,
        };
      }
      zoomRef.current = next;
      setZoom(next);
    },
    [viewport],
  );

  // After the zoomed layout is in, scroll so the anchor point is back where it was.
  useLayoutEffect(() => {
    const anchor = zoomAnchorRef.current;
    if (!anchor || !viewport) return;
    zoomAnchorRef.current = null;
    viewport.scrollLeft = anchor.rx * viewport.scrollWidth - anchor.ox;
    viewport.scrollTop = anchor.ry * viewport.scrollHeight - anchor.oy;
  }, [viewport, zoom]);

  // Ctrl/⌘ + wheel (and trackpad pinch, which arrives as one) zooms at the
  // cursor; two fingers pinch-zoom on touch screens. Both need non-passive
  // listeners so the browser doesn't zoom the whole site instead.
  useEffect(() => {
    if (!viewport) return;
    let pinch: { distance: number; zoom: number } | null = null;
    const spread = (touches: TouchList) =>
      Math.hypot(
        touches[0].clientX - touches[1].clientX,
        touches[0].clientY - touches[1].clientY,
      );
    const onWheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      changeZoom(zoomRef.current * Math.exp(-event.deltaY / 300), {
        x: event.clientX,
        y: event.clientY,
      });
    };
    const onTouchStart = (event: TouchEvent) => {
      if (event.touches.length === 1) pinchedRef.current = false;
      if (event.touches.length !== 2) return;
      pinchedRef.current = true;
      pinch = { distance: spread(event.touches), zoom: zoomRef.current };
    };
    const onTouchMove = (event: TouchEvent) => {
      if (!pinch || event.touches.length !== 2) return;
      event.preventDefault();
      const [a, b] = [event.touches[0], event.touches[1]];
      changeZoom((pinch.zoom * spread(event.touches)) / Math.max(1, pinch.distance), {
        x: (a.clientX + b.clientX) / 2,
        y: (a.clientY + b.clientY) / 2,
      });
    };
    const onTouchEnd = (event: TouchEvent) => {
      if (event.touches.length < 2) pinch = null;
    };
    viewport.addEventListener("wheel", onWheel, { passive: false });
    viewport.addEventListener("touchstart", onTouchStart, { passive: true });
    viewport.addEventListener("touchmove", onTouchMove, { passive: false });
    viewport.addEventListener("touchend", onTouchEnd);
    viewport.addEventListener("touchcancel", onTouchEnd);
    return () => {
      viewport.removeEventListener("wheel", onWheel);
      viewport.removeEventListener("touchstart", onTouchStart);
      viewport.removeEventListener("touchmove", onTouchMove);
      viewport.removeEventListener("touchend", onTouchEnd);
      viewport.removeEventListener("touchcancel", onTouchEnd);
    };
  }, [changeZoom, viewport]);

  // Drag with the mouse to move around a page that is bigger than the view.
  // Touch already pans natively.
  const panHandlers = {
    onPointerDown: (event: ReactPointerEvent<HTMLDivElement>) => {
      if (event.pointerType !== "mouse" || event.button !== 0 || !viewport) return;
      if (event.target instanceof Element && event.target.closest("button, a, input, select")) return;
      const overflows =
        viewport.scrollWidth > viewport.clientWidth + 1 ||
        viewport.scrollHeight > viewport.clientHeight + 1;
      if (!overflows) return;
      event.preventDefault();
      panRef.current = {
        id: event.pointerId,
        x: event.clientX,
        y: event.clientY,
        left: viewport.scrollLeft,
        top: viewport.scrollTop,
        moved: false,
      };
    },
    onPointerMove: (event: ReactPointerEvent<HTMLDivElement>) => {
      const pan = panRef.current;
      if (!pan || pan.id !== event.pointerId || !viewport) return;
      const dx = event.clientX - pan.x;
      const dy = event.clientY - pan.y;
      if (!pan.moved && Math.abs(dx) + Math.abs(dy) < PAN_THRESHOLD) return;
      if (!pan.moved) {
        pan.moved = true;
        setPanning(true);
        event.currentTarget.setPointerCapture?.(event.pointerId);
      }
      viewport.scrollLeft = pan.left - dx;
      viewport.scrollTop = pan.top - dy;
    },
    onPointerUp: (event: ReactPointerEvent<HTMLDivElement>) => {
      const pan = panRef.current;
      if (!pan || pan.id !== event.pointerId) return;
      panRef.current = null;
      if (pan.moved) {
        // The click that ends a drag must not turn the page.
        suppressClickRef.current = true;
        setPanning(false);
        if (event.currentTarget.hasPointerCapture?.(event.pointerId)) {
          event.currentTarget.releasePointerCapture(event.pointerId);
        }
      }
    },
  };

  const navigateTo = useCallback(
    (nextPage: number, behavior: ScrollBehavior = "smooth") => {
      const boundedPage = Math.max(1, Math.min(totalPages, nextPage));
      activePageRef.current = boundedPage;
      setDraftPage(boundedPage);
      onPageChange(boundedPage);
      if (mode === "continuous") scrollToPage(boundedPage, behavior);
    },
    [mode, onPageChange, scrollToPage, totalPages],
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

  /** True when the keyboard currently belongs to this reader. */
  const ownsKeyboard = useCallback(() => {
    if (keyboardScope === "global" || fullscreen) return true;
    const stage = stageRef.current;
    return Boolean(stage && stage.contains(document.activeElement));
  }, [fullscreen, keyboardScope]);

  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => {
      // A focused control (the page slider, a text field) handles its own keys.
      if (event.defaultPrevented) return;
      if (
        event.target instanceof HTMLElement &&
        event.target.closest(
          "input, select, textarea, [contenteditable='true'], [role='slider']",
        )
      ) {
        return;
      }
      if (!ownsKeyboard()) return;
      const nextKey = direction === "rtl" ? "ArrowLeft" : "ArrowRight";
      const previousKey = direction === "rtl" ? "ArrowRight" : "ArrowLeft";
      if (event.key === nextKey && page < totalPages) {
        event.preventDefault();
        turnPage(1);
      } else if (event.key === previousKey && page > 1) {
        event.preventDefault();
        turnPage(-1);
      } else if (event.key === "Escape" && nativeFullscreen) {
        void document.exitFullscreen().catch(() => undefined);
      } else if (
        ["ArrowDown", "ArrowUp", "PageDown", "PageUp"].includes(event.key) &&
        !event.ctrlKey && !event.metaKey && !event.altKey
      ) {
        // Up and down move through the pages wherever the focus is, so
        // continuous scroll reads from the keyboard without clicking the
        // pages first. They also move a single page that is taller than the view.
        if (!viewport || viewport.scrollHeight <= viewport.clientHeight + 1) return;
        event.preventDefault();
        const sign = event.key === "ArrowDown" || event.key === "PageDown" ? 1 : -1;
        const distance = event.key.startsWith("Page")
          ? viewport.clientHeight * 0.9
          : event.repeat ? KEY_SCROLL_REPEAT : KEY_SCROLL_STEP;
        // A held key repeats faster than a smooth scroll can finish.
        viewport.scrollBy({
          top: sign * distance,
          behavior: event.repeat ? "auto" : "smooth",
        });
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [direction, nativeFullscreen, ownsKeyboard, page, totalPages, turnPage, viewport]);

  useEffect(() => {
    const preventCasualSave = (event: KeyboardEvent) => {
      if (
        (event.ctrlKey || event.metaKey) &&
        event.key.toLowerCase() === "s" &&
        ownsKeyboard()
      ) {
        event.preventDefault();
      }
    };
    window.addEventListener("keydown", preventCasualSave);
    return () => window.removeEventListener("keydown", preventCasualSave);
  }, [ownsKeyboard]);

  const exitFullscreen = () => {
    if (pseudoFullscreen) {
      continuousTargetRef.current = activePageRef.current;
      setPseudoFullscreen(false);
    }
    if (document.fullscreenElement && document.fullscreenElement === stageRef.current) {
      void document.exitFullscreen().catch(() => undefined);
    }
  };

  const toggleFullscreen = async () => {
    if (fullscreen) {
      exitFullscreen();
      return;
    }
    const stage = stageRef.current;
    if (stage && document.fullscreenEnabled && stage.requestFullscreen) {
      try {
        await stage.requestFullscreen();
        return;
      } catch {
        // Fall through to the in-page fallback.
      }
    }
    continuousTargetRef.current = activePageRef.current;
    setPseudoFullscreen(true);
  };

  /** Runs a toolbar action that opens a dialog, which fullscreen would hide. */
  const runAction = (action: () => void) => {
    exitFullscreen();
    action();
  };

  const retryPage = (pageNumber: number) => {
    loadedRef.current.delete(pageNumber);
    setPageErrors((current) => {
      const next = { ...current };
      delete next[pageNumber];
      return next;
    });
    void loadPage(pageNumber);
  };

  const updateFilter = (patch: Partial<PageFilter>) =>
    setFilter((current) => ({ ...current, ...patch }));
  const filterChanged = (Object.keys(DEFAULT_FILTER) as (keyof PageFilter)[]).some(
    (key) => filter[key] !== DEFAULT_FILTER[key],
  );
  // Grayscale and inversion recolour the page itself. The colour filter is a
  // sheet laid over it, and brightness dims or lifts the result of both.
  const inkFilter =
    [filter.grayscale && "grayscale(1)", filter.inverted && "invert(1)"]
      .filter(Boolean)
      .join(" ") || undefined;
  const brightnessFilter =
    filter.customBrightness && filter.brightness !== 100
      ? `brightness(${filter.brightness / 100})`
      : undefined;

  const pageImage = (
    pageNumber: number,
    className: string,
    imageStyle?: CSSProperties,
  ) => {
    const src = imageUrls[pageNumber];
    if (src) {
      return (
        // isolate: the colour sheet blends with this page only, never with
        // the dark stage behind it.
        <div
          className="relative isolate shrink-0 select-none"
          style={{ ...imageStyle, filter: brightnessFilter }}
        >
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
            style={{ filter: inkFilter }}
          />
          {filter.colorFilter && (
            <span
              aria-hidden="true"
              className="pointer-events-none absolute inset-0"
              style={{
                backgroundColor: `rgba(${filter.red}, ${filter.green}, ${filter.blue}, ${filter.intensity / 100})`,
                mixBlendMode: filter.blend,
              }}
            />
          )}
        </div>
      );
    }
    if (pageErrors[pageNumber]) {
      return (
        <div className="flex min-h-48 flex-col items-center justify-center gap-3 p-5 text-center">
          <p role="alert" className="max-w-md text-sm text-red-300">
            {pageErrors[pageNumber]}
          </p>
          <Button
            type="button"
            variant="outline"
            size="sm"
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
  // Wider than the view (zoomed, or a wide spread): let touch pan sideways
  // instead of treating a sideways swipe as a page turn.
  const spreadWidth =
    visiblePages.reduce((sum, pageNumber) => sum + getPageSize(pageNumber).width, 0) +
    (visiblePages.length - 1) * 4;
  const spreadHeight = Math.max(...visiblePages.map((pageNumber) => getPageSize(pageNumber).height));
  // viewportSize is the content box, so anything bigger than it overflows.
  const canPanX = mode === "page" && spreadWidth > viewportSize.width + 0.5;
  const pageOverflows = canPanX || spreadHeight > viewportSize.height + 0.5;
  const panCursor = panning ? "grabbing" : undefined;

  // Left and right are physical sides: in right-to-left reading the left
  // side moves forward.
  const canTurnFrom = (side: Side) =>
    side === "left"
      ? direction === "rtl" ? page < totalPages : page > 1
      : direction === "rtl" ? page > 1 : page < totalPages;
  const changeFromPhysicalSide = (side: Side) => {
    const progressionDelta =
      side === "left"
        ? direction === "rtl" ? 1 : -1
        : direction === "rtl" ? -1 : 1;
    turnPage(progressionDelta);
  };
  const sideLabel = (side: Side) =>
    (side === "left") === (direction === "rtl") ? labels.next : labels.previous;
  const sideFromPointer = (clientX: number): Side | null => {
    const rect = pageFrameRef.current?.getBoundingClientRect();
    if (!rect || !rect.width) return null;
    const ratio = (clientX - rect.left) / rect.width;
    if (ratio < EDGE_ZONE) return "left";
    if (ratio > 1 - EDGE_ZONE) return "right";
    return null;
  };

  useEffect(() => {
    if (mode !== "page" || !doublePage) return;
    for (const pageNumber of visiblePages) void loadPage(pageNumber);
  }, [doublePage, loadPage, mode, visiblePages]);

  const hasActions = Boolean(onDetails || onEdit || onDelete);
  const actions = [
    onDetails && { key: "details", label: labels.details, icon: <Info className="size-4" />, run: onDetails, destructive: false },
    onEdit && { key: "edit", label: labels.edit, icon: <Pencil className="size-4" />, run: onEdit, destructive: false },
    onDelete && { key: "delete", label: labels.delete, icon: <Trash2 className="size-4" />, run: onDelete, destructive: true },
  ].filter((action) => Boolean(action)) as {
    key: string;
    label: string;
    icon: ReactNode;
    run: () => void;
    destructive: boolean;
  }[];

  const stage = (
    <div
      ref={stageRef}
      data-manga-reader=""
      role="region"
      aria-label={labels.reader}
      className={cn(
        "flex min-h-0 flex-1 flex-col gap-2 overflow-hidden bg-card",
        className,
        fullscreen && "fixed inset-0 z-[200] h-dvh w-screen bg-background p-2 sm:p-4",
        pseudoFullscreen &&
          "pt-[max(0.5rem,env(safe-area-inset-top))] pb-[max(0.5rem,env(safe-area-inset-bottom))]",
      )}
    >
      <header className="flex shrink-0 items-center gap-2 border-2 border-foreground bg-card py-1 pl-3 pr-1">
        <p className="min-w-0 flex-1 truncate text-sm font-semibold" title={title}>
          {title}
        </p>
        <div className="flex shrink-0 items-center gap-1 sm:gap-1.5">
          {hasActions && (
            <>
              <div className="hidden items-center gap-0.5 border-r border-foreground pr-1.5 sm:flex">
                {actions.map((action) => (
                  <Button
                    key={action.key}
                    type="button"
                    variant="ghost"
                    size="icon"
                    aria-label={action.label}
                    title={action.label}
                    className={cn(
                      action.destructive &&
                        "text-destructive hover:bg-destructive hover:text-background",
                    )}
                    onClick={() => runAction(action.run)}
                  >
                    {action.icon}
                  </Button>
                ))}
              </div>
              <div className="sm:hidden">
                <ReaderControlPopover
                  label={labels.more}
                  icon={<MoreHorizontal />}
                  contentClassName="w-52 p-0"
                >
                  {(close) => actions.map((action) => (
                    <button
                      key={action.key}
                      type="button"
                      className={cn(
                        "flex min-h-11 w-full items-center gap-2 px-3 text-left text-sm font-medium outline-none transition-colors hover:bg-foreground hover:text-background focus-visible:bg-foreground focus-visible:text-background",
                        action.destructive && "text-destructive hover:bg-destructive focus-visible:bg-destructive",
                      )}
                      onClick={() => {
                        close();
                        runAction(action.run);
                      }}
                    >
                      {action.icon} {action.label}
                    </button>
                  ))}
                </ReaderControlPopover>
              </div>
            </>
          )}
          <ReaderControlPopover label={labels.displayMode} icon={<Settings2 />}>
            <Tabs
              value={settingsTab}
              onValueChange={(value) => setSettingsTab(value === "filter" ? "filter" : "general")}
            >
              <TabsList className="grid w-full grid-cols-2" aria-label={labels.settingsTabs}>
                <TabsTrigger value="general" className="h-9 w-full py-0">
                  {labels.general}
                </TabsTrigger>
                <TabsTrigger value="filter" className="h-9 w-full py-0">
                  {labels.customFilter}
                </TabsTrigger>
              </TabsList>
            </Tabs>
            {settingsTab === "general" ? (
            <div className="mt-3 space-y-3.5">
              <ControlGroup label={labels.layout}>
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
                <ControlGroup label={labels.spread}>
                  <ControlOption
                    label={labels.firstPageOffset}
                    selected={firstPageOffset}
                    onClick={() => setFirstPageOffset((current) => !current)}
                  />
                </ControlGroup>
              )}
              {mode === "continuous" && (
                <ControlGroup label={labels.pageGap}>
                  <ControlOption
                    label={labels.gapBetweenPages}
                    selected={pageGap}
                    onClick={() => changePageGap(true)}
                  />
                  <ControlOption
                    label={labels.noGap}
                    selected={!pageGap}
                    onClick={() => changePageGap(false)}
                  />
                </ControlGroup>
              )}
            </div>
            ) : (
            <div className="mt-3 space-y-3">
              <div className="border border-foreground bg-card">
                <ControlOption
                  label={labels.customBrightness}
                  selected={filter.customBrightness}
                  onClick={() => updateFilter({ customBrightness: !filter.customBrightness })}
                />
                {filter.customBrightness && (
                  <FilterSlider
                    label={labels.brightness}
                    value={filter.brightness}
                    min={20}
                    max={200}
                    step={5}
                    format={(value) => `${Math.round(value)}%`}
                    onValueChange={(brightness) => updateFilter({ brightness })}
                  />
                )}
                <ControlOption
                  label={labels.grayscale}
                  selected={filter.grayscale}
                  onClick={() => updateFilter({ grayscale: !filter.grayscale })}
                />
                <ControlOption
                  label={labels.inverted}
                  selected={filter.inverted}
                  onClick={() => updateFilter({ inverted: !filter.inverted })}
                />
                <ControlOption
                  label={labels.customColorFilter}
                  selected={filter.colorFilter}
                  onClick={() => updateFilter({ colorFilter: !filter.colorFilter })}
                />
                {filter.colorFilter && (
                  <>
                    {COLOR_CHANNELS.map((channel) => (
                      <FilterSlider
                        key={channel}
                        label={labels[channel]}
                        value={filter[channel]}
                        min={0}
                        max={255}
                        step={1}
                        format={(value) => String(Math.round(value))}
                        onValueChange={(value) => updateFilter({ [channel]: value })}
                      />
                    ))}
                    <FilterSlider
                      label={labels.intensity}
                      value={filter.intensity}
                      min={10}
                      max={100}
                      step={5}
                      format={(value) => `${Math.round(value)}%`}
                      onValueChange={(intensity) => updateFilter({ intensity })}
                    />
                    <div className="px-3 pb-3 pt-2.5">
                      <p className="text-xs font-semibold text-muted-foreground">
                        {labels.blendMode}
                      </p>
                      <div
                        role="group"
                        aria-label={labels.blendMode}
                        className="mt-1.5 grid grid-cols-3 gap-px border border-foreground bg-border"
                      >
                        {BLEND_MODES.map((blend) => (
                          <button
                            key={blend.value}
                            type="button"
                            aria-pressed={filter.blend === blend.value}
                            className={cn(
                              "min-h-9 px-1 text-xs outline-none transition-colors hover:bg-foreground hover:text-background focus-visible:bg-foreground focus-visible:text-background",
                              filter.blend === blend.value
                                ? "bg-foreground font-semibold text-background"
                                : "bg-card font-medium text-muted-foreground",
                            )}
                            onClick={() => updateFilter({ blend: blend.value })}
                          >
                            {labels[blend.label]}
                          </button>
                        ))}
                      </div>
                    </div>
                  </>
                )}
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="w-full"
                disabled={!filterChanged}
                onClick={() => setFilter(DEFAULT_FILTER)}
              >
                {labels.resetFilters}
              </Button>
            </div>
            )}
          </ReaderControlPopover>
          <ReaderControlPopover label={labels.zoom} icon={<ZoomIn />}>
            <InlineSlider
              label={labels.zoom}
              aria-label={labels.zoom}
              value={zoom}
              min={50}
              max={200}
              step={10}
              format={(value) => `${Math.round(value)}%`}
              onValueChange={(value) => changeZoom(value)}
            />
          </ReaderControlPopover>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={fullscreen ? labels.exitFullscreen : labels.enterFullscreen}
            title={fullscreen ? labels.exitFullscreen : labels.enterFullscreen}
            onClick={() => void toggleFullscreen()}
          >
            {fullscreen ? <Minimize /> : <Maximize />}
          </Button>
          {onClose && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label={labels.close}
              title={labels.close}
              onClick={() => {
                exitFullscreen();
                onClose();
              }}
            >
              <X />
            </Button>
          )}
        </div>
      </header>

      {mode === "page" ? (
        <div
          ref={pageFrameRef}
          className="relative flex min-h-0 flex-1 overflow-hidden border-2 border-foreground bg-neutral-950"
        >
          <div
            ref={setViewport}
            role="group"
            tabIndex={0}
            aria-label={`${labels.page} ${page} ${labels.of} ${totalPages}`}
            className={cn(
              // overscroll-contain keeps the page behind from scrolling once
              // the reader reaches an end.
              "flex min-h-0 min-w-0 flex-1 overflow-auto overscroll-contain p-2 outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-white/70 sm:p-4",
              // Pinch is handled by the reader (it zooms the page, not the site).
              canPanX ? "touch-pan-x touch-pan-y" : "touch-pan-y",
            )}
            style={{
              cursor:
                panCursor ??
                (hoverSide && canTurnFrom(hoverSide)
                  ? "pointer"
                  : pageOverflows ? "grab" : undefined),
            }}
            onContextMenu={(event) => {
              if ((event.target as Element).closest("img")) event.preventDefault();
            }}
            onPointerDown={panHandlers.onPointerDown}
            onPointerMove={(event) => {
              panHandlers.onPointerMove(event);
              if (event.pointerType !== "mouse" || panRef.current?.moved) return;
              const side = sideFromPointer(event.clientX);
              setHoverSide((current) => (current === side ? current : side));
            }}
            onPointerUp={panHandlers.onPointerUp}
            onPointerCancel={panHandlers.onPointerUp}
            onPointerLeave={() => setHoverSide(null)}
            onClick={(event) => {
              if (suppressClickRef.current) {
                suppressClickRef.current = false;
                return;
              }
              if (
                event.target instanceof Element &&
                event.target.closest("button, a, input, select")
              ) {
                return;
              }
              const side = sideFromPointer(event.clientX);
              if (side && canTurnFrom(side)) changeFromPhysicalSide(side);
            }}
            onTouchStart={(event) => {
              touchStartXRef.current = event.touches[0]?.clientX ?? null;
            }}
            onTouchEnd={(event) => {
              const startX = touchStartXRef.current;
              touchStartXRef.current = null;
              // No page turn while panning a zoomed page or after a pinch.
              if (
                canPanX ||
                pinchedRef.current ||
                (event.target instanceof Element &&
                  event.target.closest("button, select, input"))
              ) {
                return;
              }
              const endX = event.changedTouches[0]?.clientX;
              if (startX === null || endX === undefined || Math.abs(endX - startX) < 50) return;
              const swipedLeft = endX < startX;
              const nextPage = direction === "rtl" ? !swipedLeft : swipedLeft;
              if (nextPage ? page < totalPages : page > 1) turnPage(nextPage ? 1 : -1);
            }}
          >
            {/* Auto margins centre the spread while it fits and fall back to
                the start edge when it overflows, so every edge stays
                reachable by scrolling (flex centring would cut off the top). */}
            <div
              className={cn(
                "m-auto flex w-max shrink-0 items-center gap-1",
                direction === "rtl" && "flex-row-reverse",
              )}
            >
              {visiblePages.map((pageNumber) => (
                <div
                  key={pageNumber}
                  className="flex shrink-0 justify-center overflow-visible"
                  style={getPageSize(pageNumber)}
                >
                  {pageImage(pageNumber, "size-full", { width: "100%", height: "100%" })}
                </div>
              ))}
            </div>
          </div>
          {(["left", "right"] as const).map((side) => (
            <span
              key={side}
              aria-hidden="true"
              className={cn(
                "pointer-events-none absolute inset-y-0 flex w-[22%] items-center text-white/80 transition-opacity duration-200",
                side === "left"
                  ? "left-0 justify-start bg-white/[0.06] pl-3 sm:pl-6"
                  : "right-0 justify-end bg-white/[0.06] pr-3 sm:pr-6",
                hoverSide === side && canTurnFrom(side) ? "opacity-100" : "opacity-0",
              )}
            >
              {side === "left"
                ? <ChevronLeft className="size-8 drop-shadow" />
                : <ChevronRight className="size-8 drop-shadow" />}
            </span>
          ))}
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 overflow-hidden border-2 border-foreground bg-neutral-950">
          <aside className="flex w-12 shrink-0 border-r border-white/10 bg-neutral-900/60 p-1.5 sm:w-14">
            <InlineSlider
              label={labels.page}
              aria-label={labels.page}
              orientation="vertical"
              value={page}
              min={1}
              max={totalPages}
              step={1}
              format={(value) => `${Math.round(value)} / ${totalPages}`}
              onValueChange={(value) => navigateTo(value, "auto")}
              className="min-h-0"
            />
          </aside>
          <div
            ref={setViewport}
            role="group"
            tabIndex={0}
            aria-label={labels.continuous}
            className="relative min-h-0 min-w-0 flex-1 touch-pan-x touch-pan-y overflow-auto overscroll-contain outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-white/70"
            style={{ cursor: panCursor ?? "grab" }}
            onContextMenu={(event) => {
              if ((event.target as Element).closest("img")) event.preventDefault();
            }}
            onPointerDown={panHandlers.onPointerDown}
            onPointerMove={panHandlers.onPointerMove}
            onPointerUp={panHandlers.onPointerUp}
            onPointerCancel={panHandlers.onPointerUp}
          >
            {/* w-max + auto margins: zoomed pages stay reachable on both
                sides. Each page is exactly its own size, so zooming out
                brings pages closer instead of leaving holes. The small gap
                between them is the reader's choice. */}
            <div className={cn("flex w-max min-w-full flex-col", pageGap && "gap-2 py-2")}>
              {Array.from({ length: totalPages }, (_, index) => {
                const pageNumber = index + 1;
                const size = getPageSize(pageNumber);
                return (
                  <section
                    key={pageNumber}
                    data-reader-page={pageNumber}
                    aria-label={`${labels.page} ${pageNumber}`}
                    className="mx-auto flex shrink-0 justify-center overflow-hidden"
                    style={size}
                  >
                    {pageImage(pageNumber, "size-full", size)}
                  </section>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {mode === "page" && (
        <footer className="flex shrink-0 items-center gap-2 border-2 border-foreground bg-card p-1.5">
          <Button
            type="button"
            variant="outline"
            size="icon"
            aria-label={sideLabel("left")}
            disabled={!canTurnFrom("left")}
            className="size-10 shrink-0 sm:size-9"
            onClick={() => changeFromPhysicalSide("left")}
          >
            <ChevronLeft />
          </Button>
          <div className="min-w-0 flex-1">
            {/* Right to left mirrors the slider: page 1 sits at the right and
                the fill grows leftwards, while the numbers stay true. */}
            <InlineSlider
              key={direction}
              label={labels.page}
              aria-label={labels.page}
              reverse={direction === "rtl"}
              value={draftPage}
              min={1}
              max={totalPages}
              step={1}
              format={(value) => `${Math.round(value)} / ${totalPages}`}
              onValueChange={(value) => navigateTo(value)}
            />
          </div>
          <Button
            type="button"
            variant="outline"
            size="icon"
            aria-label={sideLabel("right")}
            disabled={!canTurnFrom("right")}
            className="size-10 shrink-0 sm:size-9"
            onClick={() => changeFromPhysicalSide("right")}
          >
            <ChevronRight />
          </Button>
        </footer>
      )}
    </div>
  );

  return pseudoFullscreen ? createPortal(stage, document.body) : stage;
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
      <p className="text-xs font-semibold text-muted-foreground">{label}</p>
      <div className="border border-foreground bg-card">{children}</div>
    </div>
  );
}

/** A slider that sits as one row inside a settings box. */
function FilterSlider({
  label,
  value,
  min,
  max,
  step,
  format,
  onValueChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  format: (value: number) => string;
  onValueChange: (value: number) => void;
}) {
  return (
    <div className="border-b border-border last:border-b-0">
      <InlineSlider
        label={label}
        aria-label={label}
        value={value}
        min={min}
        max={max}
        step={step}
        format={format}
        onValueChange={onValueChange}
      />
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
      className={cn(
        "flex min-h-10 w-full items-center justify-between gap-3 border-b border-border px-3 py-2 text-left text-sm outline-none transition-colors last:border-b-0 hover:bg-foreground hover:text-background focus-visible:bg-foreground focus-visible:text-background",
        selected ? "bg-muted font-semibold text-foreground" : "text-muted-foreground",
      )}
      onClick={onClick}
    >
      {label}
      {selected && <span aria-hidden="true" className="size-2.5 shrink-0 bg-primary" />}
    </button>
  );
}
