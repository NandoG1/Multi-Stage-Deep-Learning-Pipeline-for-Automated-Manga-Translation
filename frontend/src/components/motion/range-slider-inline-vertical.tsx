"use client";

import {
  animate,
  motion,
  useMotionValue,
  useReducedMotion,
  useTransform,
} from "motion/react";
import {
  type PointerEvent,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import type { InlineSliderProps } from "@/components/motion/range-slider-inline";
import { SPRING_GLIDE } from "@/lib/ease";
import { useSlider } from "@/lib/hooks/use-slider";
import {
  buildStops,
  HANDLE_END_INSET,
  HANDLE_START,
  mapBetweenStops,
  nearestStop,
  SPRING_BOUNCY,
  TEXT_INSET,
} from "@/lib/slider-stops";
import { capturePointer, releasePointer, TOUCH_GESTURE_CLASS } from "@/lib/touch";
import { cn } from "@/lib/utils";

/**
 * The vertical twin of the inline slider: the same track, inset fill, dots and
 * parting thumb, turned on its side. The smallest value sits at the top so the
 * fill grows downwards like a scroll position; `reverse` puts it at the bottom.
 */
export function VerticalInlineSlider({
  label,
  format = String,
  showTicks = true,
  reverse = false,
  className,
  ...options
}: InlineSliderProps) {
  const reduce = useReducedMotion();
  const step = options.step && options.step > 0 ? options.step : 1;
  const precision = step.toFixed(6).replace(/0+$/, "").split(".")[1]?.length ?? 0;
  const { current, min, max, commit, trackProps, sliderProps } = useSlider({
    ...options,
    step: 10 ** -precision,
    "aria-label": options["aria-label"] ?? label,
    formatValueText: options.formatValueText ?? format,
  });
  const labelRef = useRef<HTMLSpanElement>(null);
  const readoutRef = useRef<HTMLSpanElement>(null);
  const [geometry, setGeometry] = useState({
    height: 240,
    labelHeight: 22,
    readoutHeight: 24,
  });
  const [dragging, setDragging] = useState(false);
  const dragFrame = useRef<number | null>(null);
  const pendingDragValue = useRef<number | null>(null);
  const gesture = useRef<{
    id: number;
    top: number;
    offset: number;
    y: number;
  } | null>(null);

  useLayoutEffect(() => {
    const track = trackProps.ref.current;
    const labelElement = labelRef.current;
    const readout = readoutRef.current;
    if (!track || !labelElement || !readout) return;
    const measure = () => {
      const height = track.getBoundingClientRect().height;
      if (!height) return;
      const next = {
        height,
        labelHeight: labelElement.getBoundingClientRect().height,
        readoutHeight: readout.getBoundingClientRect().height,
      };
      setGeometry((previous) =>
        previous.height === next.height && previous.labelHeight === next.labelHeight &&
        previous.readoutHeight === next.readoutHeight ? previous : next,
      );
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(track);
    observer.observe(labelElement);
    observer.observe(readout);
    return () => observer.disconnect();
  }, [trackProps.ref]);

  const endY = Math.max(HANDLE_START, geometry.height - HANDLE_END_INSET);
  const stops = useMemo(
    () => buildStops({ min, max, step, start: HANDLE_START, end: endY, reverse }),
    [min, max, step, endY, reverse],
  );
  const restingY = mapBetweenStops(stops.byValue, current, "value", "pos");
  // As in the horizontal slider, one motion value owns the thumb for the whole
  // gesture: pointer movement writes pixels, release and keys use a spring.
  const handleY = useMotionValue(restingY);
  const restingTarget = useRef(restingY);
  const settleTo = useCallback((y: number) => {
    restingTarget.current = y;
    handleY.jump(handleY.get());
    if (reduce) handleY.jump(y);
    else animate(handleY, y, { type: "spring", ...SPRING_GLIDE });
  }, [handleY, reduce]);
  useLayoutEffect(() => {
    if (gesture.current || restingTarget.current === restingY) return;
    settleTo(restingY);
  }, [restingY, settleTo]);
  useEffect(() => () => {
    handleY.stop();
    if (dragFrame.current !== null) cancelAnimationFrame(dragFrame.current);
  }, [handleY]);

  // Slide a fixed-size fill inside the inset clipping window, from the top
  // (or from the bottom when reversed) down to the thumb.
  const fillY = useTransform(handleY, (y) => {
    if (reverse) {
      const top = y <= HANDLE_START ? 2 : y - 4;
      return top - 2;
    }
    const bottom = y >= endY ? geometry.height - 2 : y + 8;
    return bottom - geometry.height + 2;
  });
  // The thumb parts into two dots while it crosses the label or the readout.
  const split = useTransform(handleY, (y) => {
    const overlap = (start: number, end: number) => Math.max(0, Math.min(
      1,
      (y + 4 - start) / 6,
      (end - y) / 6,
    ));
    return Math.max(
      overlap(TEXT_INSET, TEXT_INSET + geometry.labelHeight),
      overlap(
        geometry.height - TEXT_INSET - geometry.readoutHeight,
        geometry.height - TEXT_INSET,
      ),
    );
  });
  const stemOpacity = useTransform(split, (amount) => 1 - amount);
  const capStart = useTransform(split, (amount) => -amount);
  const capEnd = useTransform(split, (amount) => amount);
  const labelBounds = { start: TEXT_INSET, end: TEXT_INSET + geometry.labelHeight };
  const readoutBounds = {
    start: geometry.height - TEXT_INSET - geometry.readoutHeight,
    end: geometry.height - TEXT_INSET,
  };
  const overlapsText = (y: number, bounds: { start: number; end: number }) =>
    y + 2 >= bounds.start && y - 2 <= bounds.end;
  const ticks = showTicks
    ? stops.byPosition
      .map((stop) => stop.pos)
      .filter((y) => !overlapsText(y, labelBounds) && !overlapsText(y, readoutBounds))
    : [];

  const queueDragCommit = (value: number) => {
    pendingDragValue.current = value;
    if (dragFrame.current !== null) return;
    dragFrame.current = requestAnimationFrame(() => {
      dragFrame.current = null;
      if (pendingDragValue.current !== null) commit(pendingDragValue.current);
      pendingDragValue.current = null;
    });
  };

  const cancelDragCommit = () => {
    if (dragFrame.current !== null) cancelAnimationFrame(dragFrame.current);
    dragFrame.current = null;
    pendingDragValue.current = null;
  };

  const endGesture = (event: PointerEvent<HTMLDivElement>) => {
    const active = gesture.current;
    if (!active || active.id !== event.pointerId) return;
    // Clear before releasing capture: its lost-capture event must not commit twice.
    gesture.current = null;
    cancelDragCommit();
    setDragging(false);
    if (!options.disabled && geometry.height > 0) {
      const y = event.type === "pointerup"
        ? event.clientY - active.top - active.offset
        : active.y;
      const stop = nearestStop(stops.byPosition, y);
      commit(stop.value);
      settleTo(options.value === undefined ? stop.pos : restingY);
    } else {
      settleTo(restingY);
    }
    releasePointer(event.currentTarget, event.pointerId);
  };

  const higherStop = stops.byValue.find((stop) => stop.value > current)?.value ?? max;
  const lowerStop = stops.byValue.findLast((stop) => stop.value < current)?.value ?? min;

  return (
    <div
      {...trackProps}
      onPointerDown={(event) => {
        if (options.disabled || event.button !== 0 || gesture.current) return;
        const rect = event.currentTarget.getBoundingClientRect();
        if (!rect.height) return;
        event.preventDefault();
        const pointerY = event.clientY - rect.top;
        const thumbY = handleY.get();
        // Grabbing the thumb keeps the exact grab point; a track press waits
        // for release and then glides to the nearest dot.
        const offset = Math.abs(pointerY - thumbY - 2) <= 12 ? pointerY - thumbY : 2;
        gesture.current = { id: event.pointerId, top: rect.top, offset, y: thumbY };
        setDragging(true);
        handleY.stop();
        cancelDragCommit();
        capturePointer(event.currentTarget, event.pointerId);
        event.currentTarget.querySelector<HTMLButtonElement>("[role=slider]")?.focus({ preventScroll: true });
      }}
      onPointerMove={(event) => {
        const active = gesture.current;
        if (!active || active.id !== event.pointerId || options.disabled) return;
        const y = Math.min(
          endY,
          Math.max(HANDLE_START, event.clientY - active.top - active.offset),
        );
        active.y = y;
        handleY.set(y);
        queueDragCommit(mapBetweenStops(stops.byPosition, y, "pos", "value"));
      }}
      onPointerUp={endGesture}
      onPointerCancel={endGesture}
      onLostPointerCapture={endGesture}
      className={cn(
        "relative h-full min-h-36 w-full touch-none select-none overflow-hidden rounded-lg bg-muted",
        TOUCH_GESTURE_CLASS,
        options.disabled
          ? "pointer-events-none opacity-50"
          : "cursor-grab active:cursor-grabbing",
        className,
      )}
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 inset-y-[2px] overflow-hidden rounded-lg"
      >
        <motion.div
          className="absolute inset-0 rounded-lg bg-primary/15"
          style={{ y: fillY }}
        />
      </div>
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 text-foreground">
        <span
          ref={labelRef}
          className="absolute left-1/2 top-5 max-h-[40%] -translate-x-1/2 truncate text-sm font-medium leading-5 [writing-mode:vertical-rl]"
        >
          {label}
        </span>
        <span
          ref={readoutRef}
          className="absolute bottom-5 left-1/2 max-h-[40%] -translate-x-1/2 truncate text-[13px] font-semibold leading-[18px] tracking-tight tabular-nums [writing-mode:vertical-rl]"
        >
          {format(current)}
        </span>
        {ticks.map((top) => (
          <span
            key={top}
            className="absolute left-1/2 size-1 -translate-x-1/2 rounded-full bg-primary/40"
            style={{ top }}
          />
        ))}
      </div>
      <motion.div
        aria-hidden="true"
        animate={reduce ? undefined : { scaleX: dragging ? 1.35 : 1 }}
        transition={SPRING_BOUNCY}
        className="pointer-events-none absolute inset-x-0 top-0 mx-auto h-1 w-6 text-primary"
        style={{ y: handleY }}
      >
        <motion.span className="absolute left-0 top-0 size-1 rounded-full bg-current" style={{ x: reduce ? 0 : capStart }} />
        <motion.span className="absolute inset-y-0 left-0 h-1 w-full rounded-full bg-current" style={{ opacity: stemOpacity }} />
        <motion.span className="absolute right-0 top-0 size-1 rounded-full bg-current" style={{ x: reduce ? 0 : capEnd }} />
      </motion.div>
      <button
        type="button"
        {...sliderProps}
        role="slider"
        aria-valuenow={current}
        aria-orientation="vertical"
        onKeyDown={(event) => {
          if (options.disabled) return;
          const next = {
            ArrowDown: reverse ? lowerStop : higherStop,
            ArrowUp: reverse ? higherStop : lowerStop,
            ArrowRight: higherStop,
            ArrowLeft: lowerStop,
            Home: min,
            End: max,
            // Page keys follow the visual direction, like the arrows.
            PageUp: reverse ? max : min,
            PageDown: reverse ? min : max,
          }[event.key];
          if (next !== undefined) {
            event.preventDefault();
            commit(next);
          }
        }}
        className="absolute inset-0 cursor-inherit touch-none rounded-lg border-0 outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary"
      />
    </div>
  );
}
