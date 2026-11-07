import { snapSliderValue } from "@/lib/hooks/use-slider";

// Shared geometry for the inline sliders, so the horizontal and vertical
// versions keep the same stops, insets and feel.
export const STOP_COUNT = 10;
export const HANDLE_START = 8;
export const HANDLE_END_INSET = 12;
export const TEXT_INSET = 20;
// Bouncy grab and release feedback for the thumb.
export const SPRING_BOUNCY = { type: "spring", stiffness: 500, damping: 14, mass: 0.7 } as const;

/** A snap stop: a value and its position along the track, in px. */
export type Stop = { value: number; pos: number };

/** Interpolates between stops. `stops` must be sorted ascending by `from`. */
export function mapBetweenStops(
  stops: Stop[],
  point: number,
  from: keyof Stop,
  to: keyof Stop,
) {
  const upperIndex = stops.findIndex((stop) => stop[from] >= point);
  const upper = stops[upperIndex < 0 ? stops.length - 1 : upperIndex];
  const lower = stops[Math.max(0, upperIndex - 1)];
  if (lower[from] === upper[from]) return upper[to];
  return lower[to] +
    ((point - lower[from]) / (upper[from] - lower[from])) * (upper[to] - lower[to]);
}

export function nearestStop(stops: Stop[], pos: number) {
  return stops.reduce((nearest, stop) =>
    Math.abs(stop.pos - pos) < Math.abs(nearest.pos - pos) ? stop : nearest,
  );
}

/**
 * Evenly spaced stops between `start` and `end`. Returns them sorted by
 * position and by value. With `reverse`, the smallest value sits at `end`.
 */
export function buildStops({
  min,
  max,
  step,
  start,
  end,
  reverse,
}: {
  min: number;
  max: number;
  step: number;
  start: number;
  end: number;
  reverse: boolean;
}) {
  const values = [...new Set(Array.from({ length: STOP_COUNT }, (_, index) =>
    snapSliderValue(min + (index / (STOP_COUNT - 1)) * (max - min), min, max, step),
  ))];
  const last = values.length - 1;
  const byPosition = values.map((_, index) => ({
    value: reverse ? values[last - index] : values[index],
    pos: last === 0 ? start : start + (index / last) * (end - start),
  }));
  return {
    byPosition,
    byValue: reverse ? [...byPosition].reverse() : byPosition,
  };
}
