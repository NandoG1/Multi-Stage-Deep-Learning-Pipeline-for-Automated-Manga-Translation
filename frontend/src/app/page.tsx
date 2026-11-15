"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { Check, LoaderCircle, Plus } from "lucide-react";
import { AnimatedToastStack, useAnimatedToastStack } from "@/components/motion/animated-toast-stack";
import { AttachmentUpload, type AttachmentUploadItem } from "@/components/motion/attachment-upload";
import { StatefulButton, type ButtonState } from "@/components/motion/button";
import {
  CenterMorphModal,
  CenterMorphModalContent,
} from "@/components/motion/center-morph-modal";
import { PdfBlobReader } from "@/components/library/pdf-blob-reader";
import { SelectField } from "@/components/select-field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useCopy, useLanguage } from "@/components/language-provider";
import { getAuthSession } from "@/lib/auth";
import { apiBlobRequest, apiRequest } from "@/lib/api";
import {
  localizeError,
  type Copy,
  type MangaStatus,
} from "@/lib/translate-copy";

/** "custom" is what the order becomes once you drag a page yourself. */
type ImageSortOrder = "upload" | "name-asc" | "name-desc" | "custom";

const MANGA_STATUSES: MangaStatus[] = [
  "Reading",
  "On-Hold",
  "Dropped",
  "Plan to Read",
  "Completed",
];

function sortAttachments(
  items: AttachmentUploadItem[],
  order: ImageSortOrder,
) {
  if (order === "upload" || order === "custom") return items;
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

/**
 * States the one thing KAI does: Japanese in, Indonesian out. The two cells
 * meet on a diagonal gutter, the way manga panels are cut.
 */
function LanguageDirection({ text }: { text: Copy["translate"] }) {
  return (
    <div
      role="group"
      aria-label={text.directionSummary}
      className="flex border-b-2 border-foreground bg-card"
    >
      <div className="flex min-w-0 flex-1 flex-col justify-center gap-0.5 bg-foreground py-3 pl-4 pr-8 text-background [clip-path:polygon(0_0,100%_0,calc(100%-1.5rem)_100%,0_100%)] sm:pl-6">
        <span className="text-xs font-medium opacity-75">{text.from}</span>
        <span lang="ja" className="lettering text-2xl sm:text-[1.75rem]">
          {text.sourceLanguageNative}
        </span>
        <span className="text-xs font-medium">{text.sourceLanguage}</span>
      </div>
      <div className="-ml-4 flex min-w-0 flex-[1.35] flex-col justify-center gap-0.5 bg-primary py-3 pl-10 pr-4 text-foreground [clip-path:polygon(1.5rem_0,100%_0,100%_100%,0_100%)] dark:text-primary-foreground sm:pr-6">
        <span className="text-xs font-medium opacity-80">{text.to}</span>
        <span lang="id" className="lettering text-lg leading-tight sm:text-[1.75rem]">
          {text.targetLanguageNative}
        </span>
        {text.targetLanguage ? (
          <span className="text-xs font-medium">{text.targetLanguage}</span>
        ) : null}
      </div>
    </div>
  );
}

export default function TranslatePage() {
  const router = useRouter();
  const { language } = useLanguage();
  const copy = useCopy();
  const text = copy.translate;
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
    setImageSortOrder("custom");
    setAttachments(items);
    clearGeneratedPdf();
    setError("");
    setTranslateState("idle");
  };

  const handleSortOrderChange = (value: string) => {
    if (value !== "upload" && value !== "name-asc" && value !== "name-desc") return;
    setImageSortOrder(value);
    clearGeneratedPdf();
    setTranslateState("idle");
    setAttachments((current) => sortAttachments(current, value));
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
      description: text.filesCount(files.length),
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
        description: text.toastReadyDescription,
        status: "success",
        duration: 7000,
      });
    } catch (requestError) {
      const message = localizeError(requestError, language);
      setError(message);
      setTranslateState("error");
      updateToast(toastId, {
        title: message,
        description: undefined,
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
      const message = localizeError(requestError, language);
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
    <main className="mx-auto w-full max-w-[1200px] flex-1 px-4 pb-20 pt-8 sm:px-8 sm:pt-14">
      <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-14">
        <section className="lg:sticky lg:top-24 lg:pt-3">
          <h1 className="lettering text-balance text-[clamp(2.1rem,7.4vw,3.5rem)]">
            {text.headline}
          </h1>
          <p className="mt-5 max-w-[46ch] text-base leading-7 text-muted-foreground">
            {text.description}
          </p>
        </section>

        <section className="panel">
          <LanguageDirection text={text} />
          <div className="p-4 sm:p-6">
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
              itemNoun="pages"
              classNames={{ dropzone: "min-h-[230px] sm:min-h-[270px]" }}
              toolbar={
                canSortImages ? (
                  <SelectField
                    value={imageSortOrder}
                    ariaLabel={text.imageOrder}
                    label={text.customOrder}
                    className="w-44 max-w-[60%]"
                    contentClassName="w-48"
                    align="end"
                    triggerClassName="h-9"
                    options={[
                      { value: "upload", label: text.uploadOrder },
                      { value: "name-asc", label: text.nameAscending },
                      { value: "name-desc", label: text.nameDescending },
                    ]}
                    onValueChange={handleSortOrderChange}
                  />
                ) : null
              }
            />

            {error && (
              <p
                role="alert"
                className="mt-4 border-l-4 border-destructive bg-destructive/10 px-3 py-2 text-sm text-destructive"
              >
                {error}
              </p>
            )}
            <StatefulButton
              className="mt-5 h-12 w-full text-base"
              size="lg"
              state={translateState}
              loadingText={text.translating}
              successText={text.completed}
              errorText={copy.common.tryAgain}
              onClick={handleTranslate}
              disabled={files.length === 0}
            >
              {text.translate}
            </StatefulButton>
          </div>
        </section>
      </div>

      {generatedPdf && previewUrl && (
        <section ref={previewSectionRef} className="panel mt-10 scroll-mt-24 sm:mt-14">
          <header className="flex flex-col gap-3 border-b-2 border-foreground p-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
            <div className="min-w-0">
              <h2 className="lettering text-xl">{text.previewTitle}</h2>
              <p className="mt-1.5 text-sm text-muted-foreground">
                {text.previewDescription}
              </p>
            </div>
            <Button
              type="button"
              size="lg"
              onClick={openAddModal}
              disabled={addedToLibrary}
              className="w-full shrink-0 sm:w-auto"
            >
              {addedToLibrary ? <Check /> : <Plus />}
              {addedToLibrary ? text.addedToLibrary : text.addToLibrary}
            </Button>
          </header>
          {/* The library's reader, embedded in the page; its maximize button
              takes the whole reader fullscreen. */}
          <div className="p-2 sm:p-4">
            <PdfBlobReader
              key={previewUrl}
              pdf={generatedPdf.blob}
              title={generatedPdf.filename}
              labels={copy.reader}
              className="h-[min(80dvh,880px)] min-h-[420px] sm:min-h-[520px]"
            />
          </div>
        </section>
      )}

      <CenterMorphModal open={addModalOpen} onOpenChange={setAddModalOpen}>
        <CenterMorphModalContent
          ariaLabel={text.addTitle}
          className="w-full max-w-lg p-5 sm:p-7"
        >
          <h2 className="mb-5 pr-10 text-lg font-bold">{text.addTitle}</h2>
          <form className="space-y-4" onSubmit={handleAddToLibrary}>
            <label className="block space-y-1.5 text-sm font-semibold">
              {text.mangaName}
              <Input
                value={addTitle}
                onChange={(event) => setAddTitle(event.target.value)}
                maxLength={150}
                required
              />
            </label>
            <div className="space-y-1.5">
              <p className="text-sm font-semibold">{text.status}</p>
              <SelectField
                value={addStatus}
                ariaLabel={text.status}
                contentClassName="w-56"
                options={MANGA_STATUSES.map((status) => ({
                  value: status,
                  label: copy.status[status],
                }))}
                onValueChange={(value) => {
                  const next = MANGA_STATUSES.find((status) => status === value);
                  if (next) setAddStatus(next);
                }}
              />
            </div>
            {addError && (
              <p
                role="alert"
                className="border-l-4 border-destructive bg-destructive/10 px-3 py-2 text-sm text-destructive"
              >
                {addError}
              </p>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="ghost"
                size="lg"
                onClick={() => setAddModalOpen(false)}
              >
                {copy.common.cancel}
              </Button>
              <Button
                type="submit"
                size="lg"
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
        classNames={{ root: "!top-[76px]" }}
        portal
      />
    </main>
  );
}
