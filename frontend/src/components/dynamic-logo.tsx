"use client";

import { useTheme } from "next-themes";
import { useEffect, type SVGProps } from "react";

export const LOGO_PATH_DATA =
  "M391.4 450.4V487.3H363.3V450.4ZM430.4 450.4H458.5V487.3H430.4ZM358.9 407C364.8 395.1 370.7 383.3 376.1 370.5H415.6C411.6 383.3 406.7 396.1 401.8 407ZM350.5 279.7C336.7 338.4 311 396.1 277 432.6C287.4 439 305.6 454.3 316 464.2V537.2C316 592.9 313 666.4 279.5 717.7C290.8 722.6 312.5 736.4 320.9 744.3C344.1 708.8 354.9 660.4 359.9 613.6H458.5V685.1C458.5 691.5 456.5 693.5 450.6 693.5C444.2 693.5 425 693.5 405.2 692.5C412.1 705.8 420.5 728.5 422 742.3C452.6 742.3 472.8 741.3 487.6 732.9C502.9 724.6 507.3 709.3 507.3 686.1V581.5C519.6 587 537.4 596.3 545.8 602.3C552.7 591.4 559.6 578.6 565.5 563.8H606.4V608.7H514.7V659.5H606.4V741.3H662.7V659.5H747V608.7H662.7V563.8H737.1V514H662.7V469.6H606.4V514H582.3C585.2 503.6 587.7 493.3 589.7 482.9L545.8 474C595.6 446.4 614.3 405 622.7 353.7H679.9C678 394.6 675.5 411.4 671.1 416.8C667.6 421.3 663.7 421.7 657.7 421.7C651.3 421.7 638 421.3 622.2 419.8C629.6 432.6 634.6 452.8 635.5 467.6C655.8 468.1 675 468.1 685.8 466.1C698.2 464.7 707.5 460.2 715.9 450.4C726.8 437 730.7 403 733.2 324.1C733.7 317.7 734.2 304.9 734.2 304.9H514.2V353.7H569.5C562.6 389.2 547.8 417.8 507.3 437.5V407H451.6C461.4 386.7 471.8 364 478.7 344.3L444.7 323.6L437.3 325.6H392.9C396.8 314.2 400.3 302.9 403.3 291.1ZM391.4 529.3V570.2H362.8L363.3 537.6V529.3ZM430.4 529.3H458.5V570.2H430.4ZM507.3 572.2V448.4C516.7 457.8 526.1 471.6 530.5 481.4L540.9 476.5C534.9 511.5 523.6 546.5 507.3 572.2Z";

export function AppLogo(props: SVGProps<SVGSVGElement>) {
  return (
    <svg
      viewBox="0 0 1024 1024"
      fill="none"
      aria-hidden="true"
      {...props}
    >
      <circle cx="512" cy="512" r="440" fill="var(--primary)" />
      <path d={LOGO_PATH_DATA} fill="var(--primary-foreground)" />
    </svg>
  );
}

function readThemeColor(context: CanvasRenderingContext2D, value: string) {
  context.clearRect(0, 0, 1, 1);
  context.fillStyle = value;
  context.fillRect(0, 0, 1, 1);

  const [red, green, blue] = context.getImageData(0, 0, 1, 1).data;
  return `#${[red, green, blue]
    .map((channel) => channel.toString(16).padStart(2, "0"))
    .join("")}`;
}

export function FaviconLogo() {
  const { resolvedTheme } = useTheme();

  useEffect(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 1;
    canvas.height = 1;
    
    const context = canvas.getContext("2d", { willReadFrequently: true });
    if (!context) return;

    const updateFavicon = () => {
      const styles = getComputedStyle(document.documentElement);
      const background = readThemeColor(context, styles.getPropertyValue("--background").trim());
      const primary = readThemeColor(context, styles.getPropertyValue("--primary").trim());
      const foreground = readThemeColor(context, styles.getPropertyValue("--foreground").trim());
      const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><circle cx="512" cy="512" r="440" fill="${background}" stroke="${primary}" stroke-width="80"/><path d="${LOGO_PATH_DATA}" fill="${foreground}"/></svg>`;
      const dataUri = `data:image/svg+xml,${encodeURIComponent(svg)}`;

      let link = document.querySelector<HTMLLinkElement>('link[rel~="icon"]');
      if (!link) {
        link = document.createElement("link");
        link.rel = "icon";
        document.head.appendChild(link);
      }
      link.type = "image/svg+xml";
      link.sizes.value = "any";
      if (link.href !== dataUri) {
        link.href = dataUri;
      }
    };

    updateFavicon();
    const observer = new MutationObserver(updateFavicon);
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "style"],
    });
    observer.observe(document.head, { childList: true, subtree: true });

    return () => observer.disconnect();
  }, [resolvedTheme]);

  return null;
}