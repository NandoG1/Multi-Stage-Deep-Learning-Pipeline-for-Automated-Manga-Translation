export const TOUCH_GESTURE_CLASS = "select-none [-webkit-touch-callout:none]";

// WebKit throws when the pointer is already gone, which is common on iOS. Losing the
// capture is harmless, so the gesture must carry on.
export function capturePointer(element: Element, pointerId: number) {
  try {
    element.setPointerCapture(pointerId);
  } catch {}
}

export function releasePointer(element: Element, pointerId: number) {
  try {
    if (element.hasPointerCapture(pointerId)) {
      element.releasePointerCapture(pointerId);
    }
  } catch {}
}
