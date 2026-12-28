"use client";

import {
  AlertCircle,
  Check,
  Info,
  LoaderCircle,
  X,
  type LucideIcon,
} from "lucide-react";
import {
  AnimatePresence,
  motion,
  useReducedMotion,
  type Transition,
} from "motion/react";
import {
  memo,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { useCopy } from "@/components/language-provider";
import { EASE_OUT } from "@/lib/ease";
import { cn } from "@/lib/utils";

type ToastStatus = "info" | "loading" | "success" | "error";

type Toast = {
  id: string;
  title: string;
  description?: string;
  status: ToastStatus;
  duration: number;
  createdAt: number;
};

type ToastInput = Pick<Toast, "title" | "description" | "status"> & {
  duration?: number;
};

const STACK_SPRING: Transition = {
  type: "spring",
  stiffness: 420,
  damping: 34,
  mass: 0.75,
};

const CONTENT_TRANSITION = {
  duration: 0.28,
  ease: EASE_OUT,
} as const;

const STATUS_ICON: Record<ToastStatus, LucideIcon> = {
  info: Info,
  loading: LoaderCircle,
  success: Check,
  error: AlertCircle,
};

const STATUS_CLASS: Record<ToastStatus, string> = {
  info: "text-background bg-foreground",
  loading: "text-primary-foreground bg-primary",
  success: "text-background bg-(--color-success)",
  error: "text-background bg-destructive",
};

let idSeed = 0;

export function useAnimatedToastStack({
  defaultDuration = 4200,
  limit,
}: { defaultDuration?: number; limit?: number } = {}) {
  const toastTimers = useRef<Map<string, { timer: number; signature: string }>>(new Map());
  const [toasts, setToasts] = useState<Toast[]>([]);

  const dismissToast = useCallback((id: string) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const showToast = useCallback(
    (input: ToastInput) => {
      const createdAt = Date.now();
      const toast: Toast = {
        duration: defaultDuration,
        ...input,
        id: `toast-${createdAt}-${idSeed++}`,
        createdAt,
      };
      setToasts((current) => {
        const next = [...current, toast];
        return typeof limit === "number" ? next.slice(-limit) : next;
      });
      return toast.id;
    },
    [defaultDuration, limit],
  );

  const updateToast = useCallback((id: string, patch: Partial<ToastInput>) => {
    setToasts((current) =>
      current.map((toast) =>
        toast.id === id
          ? {
              ...toast,
              ...patch,
              createdAt: patch.duration === undefined ? toast.createdAt : Date.now(),
            }
          : toast,
      ),
    );
  }, []);

  useEffect(() => {
    const activeIds = new Set(toasts.map((toast) => toast.id));

    toastTimers.current.forEach((entry, id) => {
      if (!activeIds.has(id)) {
        window.clearTimeout(entry.timer);
        toastTimers.current.delete(id);
      }
    });

    toasts.forEach(({ id, duration, createdAt }) => {
      const existing = toastTimers.current.get(id);

      if (duration <= 0) {
        if (existing) {
          window.clearTimeout(existing.timer);
          toastTimers.current.delete(id);
        }
        return;
      }

      const signature = `${createdAt}:${duration}`;

      if (existing?.signature === signature) {
        return;
      }

      if (existing) {
        window.clearTimeout(existing.timer);
      }

      const elapsed = Date.now() - createdAt;
      const remaining = Math.max(duration - elapsed, 0);
      const timer = window.setTimeout(() => {
        toastTimers.current.delete(id);
        dismissToast(id);
      }, remaining);

      toastTimers.current.set(id, { timer, signature });
    });
  }, [dismissToast, toasts]);

  useEffect(() => {
    const timers = toastTimers.current;

    return () => {
      timers.forEach((entry) => {
        window.clearTimeout(entry.timer);
      });
      timers.clear();
    };
  }, []);

  return useMemo(
    () => ({ toasts, showToast, updateToast, dismissToast }),
    [dismissToast, showToast, toasts, updateToast],
  );
}

export function AnimatedToastStack({
  toasts,
  onDismiss,
}: {
  toasts: Toast[];
  onDismiss: (id: string) => void;
}) {
  const [portalTarget, setPortalTarget] = useState<Element | null>(null);
  useEffect(() => setPortalTarget(document.body), []);
  if (!portalTarget) return null;

  return createPortal(
    <ol
      aria-live="polite"
      aria-atomic="false"
      className="pointer-events-none fixed left-1/2 top-[76px] z-[90] flex w-[calc(100vw-2rem)] max-w-sm -translate-x-1/2 flex-col gap-2"
    >
      <AnimatePresence initial={false} mode="popLayout">
        {toasts.slice(-4).map((toast, index) => (
          <ToastItem key={toast.id} toast={toast} index={index} onDismiss={onDismiss} />
        ))}
      </AnimatePresence>
    </ol>,
    portalTarget,
  );
}

const ToastItem = memo(function ToastItem({
  toast,
  index,
  onDismiss,
}: {
  toast: Toast;
  index: number;
  onDismiss: (id: string) => void;
}) {
  const reduce = useReducedMotion();
  const copy = useCopy();
  const { status, title, description } = toast;
  const Icon = STATUS_ICON[status];
  const icon = <Icon className="h-3.5 w-3.5" />;

  return (
    <motion.li
      layout
      initial={
        reduce
          ? { opacity: 0 }
          : { opacity: 0, y: 22, scale: 0.96, filter: "blur(10px)" }
      }
      animate={
        reduce
          ? { opacity: 1 }
          : { opacity: 1, y: 0, scale: 1, filter: "blur(0px)" }
      }
      exit={
        reduce
          ? { opacity: 0 }
          : {
              opacity: 0,
              x: 32,
              scale: 0.96,
              filter: "blur(8px)",
              transition: { duration: 0.18, ease: EASE_OUT },
            }
      }
      transition={STACK_SPRING}
      drag={reduce ? false : "x"}
      dragConstraints={{ left: 0, right: 0 }}
      dragElastic={0.18}
      onDragEnd={(_, info) => {
        if (Math.abs(info.offset.x) > 72 || Math.abs(info.velocity.x) > 520) {
          onDismiss(toast.id);
        }
      }}
      className="pointer-events-auto relative will-change-transform"
      style={{ zIndex: 20 - index }}
    >
      <div className="relative overflow-hidden border-2 border-foreground bg-card p-3">
          <div className={cn("flex gap-3", description ? "items-start" : "items-center")}>
            <motion.span
              layout
              className={cn(
                "inline-flex h-7 w-7 shrink-0 items-center justify-center ",
                description && "mt-0.5",
                STATUS_CLASS[status],
              )}
            >
              <AnimatePresence mode="popLayout" initial={false}>
                <motion.span
                  key={status}
                  initial={
                    reduce
                      ? { opacity: 0 }
                      : { opacity: 0, y: 8, scale: 0.8, filter: "blur(6px)" }
                  }
                  animate={
                    reduce
                      ? { opacity: 1 }
                      : { opacity: 1, y: 0, scale: 1, filter: "blur(0px)" }
                  }
                  exit={
                    reduce
                      ? { opacity: 0 }
                      : { opacity: 0, y: -8, scale: 0.9, filter: "blur(6px)" }
                  }
                  transition={CONTENT_TRANSITION}
                  className="inline-flex"
                >
                  {status === "loading" ? (
                    <span className="inline-flex animate-spin">{icon}</span>
                  ) : (
                    icon
                  )}
                </motion.span>
              </AnimatePresence>
            </motion.span>

            <div className="min-w-0 flex-1">
              <AnimatePresence mode="popLayout" initial={false}>
                <motion.div
                  key={`${status}-${title}`}
                  initial={
                    reduce
                      ? { opacity: 0 }
                      : { opacity: 0, y: 8, filter: "blur(6px)" }
                  }
                  animate={
                    reduce
                      ? { opacity: 1 }
                      : { opacity: 1, y: 0, filter: "blur(0px)" }
                  }
                  exit={
                    reduce
                      ? { opacity: 0 }
                      : { opacity: 0, y: -8, filter: "blur(6px)" }
                  }
                  transition={CONTENT_TRANSITION}
                >
                  <p
                    className="truncate text-sm font-medium leading-5 text-foreground"
                  >
                    {title}
                  </p>
                  {description ? (
                    <p
                      className="mt-0.5 line-clamp-2 text-xs leading-4 text-muted-foreground"
                    >
                      {description}
                    </p>
                  ) : null}
                </motion.div>
              </AnimatePresence>

            </div>

            <button
              type="button"
              onClick={() => onDismiss(toast.id)}
              aria-label={copy.toast.dismiss}
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center text-foreground transition-colors hover:bg-foreground hover:text-background"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
      </div>
    </motion.li>
  );
});
