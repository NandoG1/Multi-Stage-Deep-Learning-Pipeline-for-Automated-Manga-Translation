"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Check, FileText, LoaderCircle, Sparkles } from "lucide-react";
import { AnimatedToastStack, useAnimatedToastStack } from "@/components/motion/animated-toast-stack";
import { AttachmentUpload, type AttachmentUploadItem } from "@/components/motion/attachment-upload";
import { StatefulButton, type ButtonState } from "@/components/motion/button";
import {
  CenterMorphModal,
  CenterMorphModalContent,
} from "@/components/motion/center-morph-modal";
import {
  MorphSelect,
  MorphSelectContent,
  MorphSelectItem,
  MorphSelectTrigger,
  MorphSelectValue,
} from "@/components/motion/select-morph";
import { PdfBlobReader } from "@/components/library/pdf-blob-reader";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useLanguage } from "@/components/language-provider";
import { getAuthSession } from "@/lib/auth";
import { apiBlobRequest, apiRequest } from "@/lib/api";
import { readerCopy } from "@/lib/reader-copy";
import { translateCopy } from "@/lib/translate-copy";

type ImageSortOrder = "upload" | "name-asc" | "name-desc";
type MangaStatus = "Reading" | "On-Hold" | "Dropped" | "Plan to Read" | "Completed";

const MANGA_STATUSES: { value: MangaStatus; labelKey: keyof typeof translateCopy.EN }[] = [
  { value: "Reading", labelKey: "reading" },
  { value: "On-Hold", labelKey: "onHold" },
  { value: "Dropped", labelKey: "dropped" },
  { value: "Plan to Read", labelKey: "planToRead" },
  { value: "Completed", labelKey: "completedStatus" },
];

function sortAttachments(
  items: AttachmentUploadItem[],
  order: ImageSortOrder,
) {
  if (order === "upload") return items;
  const direction = order === "name-asc" ? 1 : -1;
  return items
    .map((item, index) => ({ item, index }))
    .sort(
      (a, b) =>
        direction *
          a.item.name.localeCompare(b.item.name, undefined, {
            numeric: true,
            sensitivity: "base",
          }) || a.index - b.index,
    )
    .map(({ item }) => item);
}

export default function TranslatePage() {
  const router = useRouter();
  const { language } = useLanguage();
  const text = translateCopy[language];
  const [attachments, setAttachments] = useState<AttachmentUploadItem[]>([]);
  const [imageSortOrder, setImageSortOrder] = useState<ImageSortOrder>("upload");
  const [translateState, setTranslateState] = useState<ButtonState>("idle");
  const [error, setError] = useState("");
  const [generatedPdf, setGeneratedPdf] = useState<{ blob: Blob; filename: string } | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const previewSectionRef = useRef<HTMLElement>(null);
  const previewUrlRef = useRef<string | null>(null);
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [addTitle, setAddTitle] = useState("");
  const [addStatus, setAddStatus] = useState<MangaStatus>("Plan to Read");
  const [addError, setAddError] = useState("");
  const [savingManga, setSavingManga] = useState(false);
  const [addedToLibrary, setAddedToLibrary] = useState(false);
  const { toasts, showToast, updateToast, dismissToast } =
    useAnimatedToastStack({ defaultDuration: 4500, limit: 3 });
  const files = attachments.flatMap((attachment) =>
    attachment.file ? [attachment.file] : [],
  );

  useEffect(() => () => {
    if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
  }, []);

  useEffect(() => {
    if (!previewUrl) return;
    previewSectionRef.current?.scrollIntoView({
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "instant"
        : "smooth",
      block: "start",
    });
  }, [previewUrl]);

  const clearGeneratedPdf = () => {
    if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
    previewUrlRef.current = null;
    setPreviewUrl(null);
    setGeneratedPdf(null);
    setAddedToLibrary(false);
  };

  const handleAttachmentsChange = (items: AttachmentUploadItem[]) => {
    setAttachments(sortAttachments(items, imageSortOrder));
    clearGeneratedPdf();
    setError("");
    setTranslateState("idle");
  };

  const handleAttachmentsReorder = (items: AttachmentUploadItem[]) => {
    setImageSortOrder("upload");
    setAttachments(items);
    clearGeneratedPdf();
    setError("");
    setTranslateState("idle");
  };

  const handleFilesAdded = (items: AttachmentUploadItem[], files: File[]) => {
    const existingFiles = attachments.flatMap((attachment) =>
      attachment.file ? [attachment.file] : [],
    );
    const combinedFiles = [...existingFiles, ...files];
    const hasInvalidExtension = files.some((file) => {
      const extension = file.name.split(".").pop()?.toLowerCase();
      return !extension || !["pdf", "png", "jpg", "jpeg"].includes(extension);
    });
    const hasPdf = combinedFiles.some((file) =>
      file.name.toLowerCase().endsWith(".pdf"),
    );
    if (
      hasInvalidExtension ||
      (hasPdf && combinedFiles.length !== 1)
    ) {
      const message = hasInvalidExtension ? text.invalidFile : text.mixedFiles;
      setAttachments((current) =>
        current.filter((attachment) => !items.some((item) => item.id === attachment.id)),
      );
      setError(message);
      setTranslateState("error");
      showToast({ title: message, status: "error" });
      return;
    }

    setError("");
    setTranslateState("idle");
  };

  const handleFilesRejected = (_files: File[], reason: "too-large" | "max-files") => {
    const message = reason === "too-large" ? text.fileTooLarge : text.tooManyFiles;
    setError(message);
    setTranslateState("error");
    showToast({ title: message, status: "error" });
  };

  const handleTranslate = async () => {
    if (files.length === 0 || translateState === "loading") return;
    setTranslateState("loading");
    setError("");
    const formData = new FormData();
    files.forEach((file) => formData.append("files", file));
    const toastId = showToast({
      title: text.toastLoading,
      description: `${files.length} ${files.length === 1 ? "file" : "files"}`,
      status: "loading",
      duration: 0,
    });

    try {
      const pdf = await apiBlobRequest("/kai/manga/translate", {
        method: "POST",
        body: formData,
      });
      const firstName = files[0].name.replace(/\.[^.]+$/, "");
      const filename = `${firstName || "manga"}.pdf`;
      if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
      const url = URL.createObjectURL(pdf);
      previewUrlRef.current = url;
      setPreviewUrl(url);
      setGeneratedPdf({ blob: pdf, filename });
      setAddedToLibrary(false);
      setTranslateState("success");
      updateToast(toastId, {
        title: text.toastReady,
        description: text.prototypeNotice,
        status: "success",
        duration: 7000,
      });
    } catch (requestError) {
      const message =
        requestError instanceof Error ? requestError.message : text.toastError;
      setError(message);
      setTranslateState("error");
      updateToast(toastId, {
        title: message,
        status: "error",
        duration: 6000,
      });
    }
  };

  const openAddModal = () => {
    if (!generatedPdf) return;
    if (!getAuthSession()) {
      const next = new URLSearchParams({
        notice: "login-required",
        next: "/library?sort_by=created_date&order=desc",
      });
      router.push(`/login?${next.toString()}`);
      return;
    }
    setAddTitle(generatedPdf.filename.replace(/\.pdf$/i, ""));
    setAddStatus("Plan to Read");
    setAddError("");
    setAddModalOpen(true);
  };

  const handleAddToLibrary = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!generatedPdf || savingManga || !addTitle.trim()) return;

    const session = getAuthSession();
    if (!session) {
      const next = new URLSearchParams({
        notice: "login-required",
        next: "/library?sort_by=created_date&order=desc",
      });
      router.push(`/login?${next.toString()}`);
      return;
    }

    setSavingManga(true);
    setAddError("");
    try {
      const formData = new FormData();
      formData.append(
        "files",
        new File([generatedPdf.blob], generatedPdf.filename, { type: "application/pdf" }),
      );
      formData.append("title", addTitle.trim());
      formData.append("status", addStatus);
      await apiRequest("/kai/manga/upload", {
        method: "POST",
        headers: { Authorization: `Bearer ${session.accessToken}` },
        body: formData,
      });
      setAddedToLibrary(true);
      setAddModalOpen(false);
      clearGeneratedPdf();
      router.push(
        "/library?sort_by=created_date&order=desc&notice=manga-added",
      );
    } catch (requestError) {
      const message =
        requestError instanceof Error ? requestError.message : text.toastError;
      setAddError(message);
      showToast({ title: message, status: "error" });
    } finally {
      setSavingManga(false);
    }
  };

  const canSortImages =
    attachments.length > 1 &&
    attachments.every((attachment) => attachment.kind === "image");

  return (
    <main className="mx-auto w-full max-w-[1240px] px-5 pb-20 pt-10 sm:px-8 sm:pt-20">
      <section className="grid items-center gap-10 lg:grid-cols-[1.03fr_0.97fr] lg:gap-16">
        <div className="relative">
          <h1 className="max-w-[680px] text-balance text-[clamp(2.45rem,10vw,5.7rem)] font-semibold leading-[0.98] tracking-[-0.075em] lg:text-[clamp(3rem,7vw,5.7rem)]">
            {text.headline}
            <br />
            <span className="text-primary">{text.accent}</span>
          </h1>
          <p className="mt-6 max-w-[490px] text-base leading-7 text-muted-foreground sm:text-lg">
            {text.description}
          </p>
        </div>

        <div className="relative">
          <div className="absolute -right-6 -top-8 size-36 rounded-full bg-primary/10 blur-3xl" aria-hidden="true" />
          <div className="relative rounded-[28px] border border-border bg-card p-3 shadow-[0_24px_80px_-48px_rgba(24,24,27,0.28)] sm:p-5">
            <AttachmentUpload
              value={attachments}
              onValueChange={handleAttachmentsChange}
              onReorder={handleAttachmentsReorder}
              onFilesAdded={handleFilesAdded}
              onFilesRejected={handleFilesRejected}
              accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
              multiple
              maxFiles={100}
              maxFileSize={100 * 1024 * 1024}
              maxTotalFileSize={100 * 1024 * 1024}
              title={text.uploadTitle}
              description={text.formats}
              attachmentsLabel={text.done}
              reorderLabel={text.reorderImage}
              classNames={{
                dropzone: "min-h-[250px] rounded-[21px] bg-muted/45 hover:bg-muted/70 sm:min-h-[290px]",
                list: "mt-3 space-y-2",
                row: "rounded-2xl border-border bg-background",
              }}
            />

            {canSortImages && (
              <label className="mt-3 flex items-center justify-between gap-3 text-sm">
                <span className="font-medium text-foreground">{text.imageOrder}</span>
                <select
                  value={imageSortOrder}
                  onChange={(event) => {
                    const order = event.currentTarget.value;
                    if (
                      order === "upload" ||
                      order === "name-asc" ||
                      order === "name-desc"
                    ) {
                      setImageSortOrder(order);
                      clearGeneratedPdf();
                      setTranslateState("idle");
                      setAttachments((current) =>
                        sortAttachments(current, order),
                      );
                    }
                  }}
                  className="h-10 rounded-xl border border-border/70 bg-card px-3 text-sm font-medium text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <option value="upload">{text.uploadOrder}</option>
                  <option value="name-asc">{text.nameAscending}</option>
                  <option value="name-desc">{text.nameDescending}</option>
                </select>
              </label>
            )}

            {error && <p className="mt-3 text-sm text-destructive" role="alert">{error}</p>}
            <StatefulButton
              className="mt-3 h-12 w-full rounded-2xl text-sm font-semibold"
              size="lg"
              state={translateState}
              loadingText={text.translating}
              successText={text.completed}
              errorText={text.tryAgain}
              icon={<ArrowRight className="size-4" />}
              onClick={handleTranslate}
              disabled={files.length === 0}
            >
              {text.translate}
            </StatefulButton>
            <p className="mt-3 text-center text-[11px] text-muted-foreground">{text.formats}</p>
          </div>
        </div>
      </section>

      {generatedPdf && previewUrl && (
        <section
          ref={previewSectionRef}
          className="mt-10 scroll-mt-24 rounded-[28px] border border-border bg-card p-3 shadow-sm sm:mt-14 sm:p-5"
        >
          <div className="mb-4 flex flex-col gap-3 rounded-2xl bg-muted/55 p-3 sm:flex-row sm:items-center sm:justify-between sm:px-4">
            <div className="flex min-w-0 items-center gap-3">
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary/10 text-primary">
                <FileText className="size-5" />
              </span>
              <div className="min-w-0">
                <h2 className="truncate text-base font-semibold tracking-tight">{text.previewTitle}</h2>
                <p className="mt-0.5 truncate text-xs text-muted-foreground">
                  {generatedPdf.filename} · {text.previewDescription}
                </p>
              </div>
            </div>
            <Button
              type="button"
              onClick={openAddModal}
              disabled={addedToLibrary}
              className="h-11 w-full shrink-0 rounded-xl sm:h-10 sm:w-auto"
            >
              {addedToLibrary ? <Check /> : <Sparkles />}
              {addedToLibrary ? text.addedToLibrary : text.addToLibrary}
            </Button>
          </div>
          {/* The library's reader, embedded in the page; its maximize button
              takes the whole reader fullscreen. */}
          <PdfBlobReader
            key={previewUrl}
            pdf={generatedPdf.blob}
            title={generatedPdf.filename}
            labels={readerCopy[language]}
            className="h-[min(80dvh,880px)] min-h-[420px] sm:min-h-[520px]"
          />
        </section>
      )}

      <CenterMorphModal open={addModalOpen} onOpenChange={setAddModalOpen}>
        <CenterMorphModalContent
          ariaLabel={text.addTitle}
          closeButtonLabel={text.closeModal}
          className="w-full max-w-lg rounded-[28px] bg-card p-5 shadow-2xl sm:p-7"
        >
          <header className="mb-5 px-9 text-center">
            <h2 className="text-xl font-semibold tracking-tight">{text.addTitle}</h2>
          </header>
          <form className="space-y-4" onSubmit={handleAddToLibrary}>
            <label className="block space-y-1.5 text-sm font-medium">
              {text.mangaName}
              <Input
                value={addTitle}
                onChange={(event) => setAddTitle(event.target.value)}
                maxLength={150}
                required
                className="h-10 rounded-xl"
              />
            </label>
            <div className="space-y-1.5">
              <p className="text-sm font-medium">
                {text.status}
              </p>
              <MorphSelect
                value={addStatus}
                onValueChange={(value) => {
                  if (MANGA_STATUSES.some((option) => option.value === value)) {
                    setAddStatus(value as MangaStatus);
                  }
                }}
                portal
              >
                <MorphSelectTrigger aria-label={text.status} className="h-10 w-full rounded-xl">
                  <MorphSelectValue />
                </MorphSelectTrigger>
                <MorphSelectContent>
                  {MANGA_STATUSES.map((option) => (
                    <MorphSelectItem key={option.value} value={option.value}>
                      {text[option.labelKey]}
                    </MorphSelectItem>
                  ))}
                </MorphSelectContent>
              </MorphSelect>
            </div>
            {addError && <p role="alert" className="text-sm text-destructive">{addError}</p>}
            <div className="flex justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="ghost"
                className="h-10 rounded-full"
                onClick={() => setAddModalOpen(false)}
              >
                {text.cancel}
              </Button>
              <Button
                type="submit"
                className="h-10 rounded-full"
                disabled={savingManga || !addTitle.trim()}
              >
                {savingManga ? <LoaderCircle className="animate-spin" /> : <Check />}
                {savingManga ? text.savingManga : text.saveManga}
              </Button>
            </div>
          </form>
        </CenterMorphModalContent>
      </CenterMorphModal>

      <AnimatedToastStack
        toasts={toasts}
        onDismiss={dismissToast}
        position="top-center"
        placement="fixed"
        classNames={{ root: "!top-[68px] lg:!top-[90px]" }}
        portal
      />
    </main>
  );
}