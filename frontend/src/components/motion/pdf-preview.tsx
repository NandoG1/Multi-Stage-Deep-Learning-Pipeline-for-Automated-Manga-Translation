"use client";

import { cn } from "@/lib/utils";

export function PdfPreview({
  src,
  title,
  className,
  hideToolbar = false,
}: {
  src: string;
  title: string;
  className?: string;
  hideToolbar?: boolean;
}) {
  const previewSrc = hideToolbar
    ? `${src}${src.includes("#") ? "&" : "#"}toolbar=0&navpanes=0&view=FitH`
    : src;

  return (
    <div className="overflow-hidden rounded-2xl bg-muted/20 shadow-sm">
      <iframe
        src={previewSrc}
        title={title}
        className={cn(
          "block h-[min(78dvh,860px)] min-h-[360px] w-full border-0 bg-transparent",
          className,
        )}
      />
    </div>
  );
}
