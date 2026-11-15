"use client";

import { useCallback, useEffect, useState } from "react";
import { LoaderCircle } from "lucide-react";
import type { PDFDocumentProxy } from "pdfjs-dist";
import { MangaReader, type MangaReaderLabels } from "@/components/library/manga-reader";
import { cn } from "@/lib/utils";

// Same long edge the backend uses when it renders library pages.
const RENDER_EDGE = 1800;

let pdfjsPromise: Promise<typeof import("pdfjs-dist")> | null = null;

/** Loads pdf.js on first use only; it needs browser APIs, so never on the server. */
function loadPdfjs() {
  pdfjsPromise ??= import("pdfjs-dist")
    .then((pdfjs) => {
      if (!pdfjs.GlobalWorkerOptions.workerPort) {
        pdfjs.GlobalWorkerOptions.workerPort = new Worker(
          new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url),
          { type: "module" },
        );
      }
      return pdfjs;
    })
    .catch((error: unknown) => {
      pdfjsPromise = null;
      throw error;
    });
  return pdfjsPromise;
}

async function renderPage(document: PDFDocumentProxy, pageNumber: number) {
  const page = await document.getPage(pageNumber);
  try {
    const base = page.getViewport({ scale: 1 });
    const scale = Math.min(3, RENDER_EDGE / Math.max(base.width, base.height, 1));
    const viewport = page.getViewport({ scale });
    const canvas = window.document.createElement("canvas");
    canvas.width = Math.ceil(viewport.width);
    canvas.height = Math.ceil(viewport.height);
    await page.render({ canvas, viewport, background: "#ffffff" }).promise;
    return await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob(
        (blob) => (blob ? resolve(blob) : reject(new Error("Could not render this page."))),
        "image/jpeg",
        0.92,
      );
    });
  } finally {
    page.cleanup();
  }
}

/**
 * The manga reader for a PDF that only exists in the browser, such as a fresh
 * translation result. Pages are rendered locally with pdf.js. Remount it (with
 * a `key`) when the PDF changes.
 */
export function PdfBlobReader({
  pdf,
  title,
  labels,
  className,
}: {
  pdf: Blob;
  title: string;
  labels: MangaReaderLabels;
  className?: string;
}) {
  const [pdfDocument, setPdfDocument] = useState<PDFDocumentProxy | null>(null);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const fallbackError = labels.pageLoadError;

  useEffect(() => {
    let cancelled = false;
    // Destroying the loading task also closes the document it opened.
    let task: { destroy: () => Promise<void> } | null = null;
    (async () => {
      const pdfjs = await loadPdfjs();
      const data = new Uint8Array(await pdf.arrayBuffer());
      if (cancelled) return;
      const loadingTask = pdfjs.getDocument({ data });
      task = loadingTask;
      const opened = await loadingTask.promise;
      if (!cancelled) setPdfDocument(opened);
    })().catch((loadError: unknown) => {
      if (cancelled) return;
      // pdf.js reports problems in English only; show the reader's wording.
      console.error(loadError);
      setError(fallbackError);
    });
    return () => {
      cancelled = true;
      void task?.destroy();
    };
  }, [fallbackError, pdf]);

  const loadPageImage = useCallback(
    (pageNumber: number) =>
      pdfDocument
        ? renderPage(pdfDocument, pageNumber)
        : Promise.reject(new Error(fallbackError)),
    [fallbackError, pdfDocument],
  );

  if (error || !pdfDocument) {
    return (
      <div
        role={error ? "alert" : "status"}
        className={cn(
          "tone flex items-center justify-center gap-2 border border-border p-6 text-center text-sm",
          error ? "text-destructive" : "text-muted-foreground",
          className,
        )}
      >
        {!error && <LoaderCircle className="size-4 animate-spin" />}
        {error || labels.opening}
      </div>
    );
  }

  return (
    <div className={cn("flex min-h-0 flex-col", className)}>
      <MangaReader
        title={title}
        pageCount={pdfDocument.numPages}
        page={page}
        loadPageImage={loadPageImage}
        labels={labels}
        onPageChange={setPage}
        keyboardScope="focus"
      />
    </div>
  );
}
