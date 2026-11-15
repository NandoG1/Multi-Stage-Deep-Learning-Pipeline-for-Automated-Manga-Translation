/**
 * Every word the interface shows, in English and Indonesian.
 *
 * Components read from here through `useCopy()` (language-provider.tsx); no
 * component keeps its own strings. Add a key to `EN` first: `ID` is typed
 * against it, so a missing translation is a type error.
 */

export type Language = "EN" | "ID";

export type MangaStatus =
  | "Reading"
  | "On-Hold"
  | "Dropped"
  | "Plan to Read"
  | "Completed";

const EN = {
  common: {
    cancel: "Cancel",
    close: "Close",
    tryAgain: "Try again",
    genericError: "Something went wrong. Try again.",
    requestFailed: (status: number) =>
      `The server could not finish this request (error ${status}). Try again.`,
  },

  nav: {
    home: "KAI home",
    main: "Main navigation",
    menu: "Navigation menu",
    openMenu: "Open menu",
    closeMenu: "Close menu",
    translate: "Translate",
    library: "Library",
    logIn: "Log in",
    signUp: "Sign up",
    logOut: "Log out",
    account: "Account",
    language: "Language",
    languageEnglish: "English",
    languageIndonesian: "Indonesian",
    appearance: "Appearance",
    switchToLight: "Switch to light mode",
    switchToDark: "Switch to dark mode",
    scrollTabsLeft: "Scroll left",
    scrollTabsRight: "Scroll right",
  },

  translate: {
    headline: "Read Japanese manga in Indonesian.",
    description:
      "Upload one PDF, or PNG, JPG, and JPEG page images. KAI finds the speech balloons, translates the Japanese text, and returns a PDF you can read in Indonesian.",
    directionSummary: "Translates from Japanese to Indonesian",
    from: "From",
    to: "To",
    sourceLanguage: "Japanese",
    sourceLanguageNative: "日本語",
    targetLanguage: "Indonesian",
    targetLanguageNative: "Bahasa Indonesia",
    translate: "Translate to Indonesian",
    translating: "Translating",
    completed: "Translated",
    toastLoading: "Translating Japanese to Indonesian",
    toastReady: "Your translation is ready",
    toastReadyDescription: "Check the pages, then add the manga to your library.",
    filesCount: (count: number) => (count === 1 ? "1 file" : `${count} files`),
    previewTitle: "Translated manga",
    previewDescription: "Check the pages before you add them to your library.",
    addToLibrary: "Add to library",
    addedToLibrary: "Added to library",
    addTitle: "Add manga to your library",
    mangaName: "Manga name",
    status: "Status",
    saveManga: "Save manga",
    savingManga: "Saving",
    mangaAdded: "Manga added to your library",
    loginRequired: "Log in to add manga to your library.",
    imageOrder: "Page order",
    uploadOrder: "As uploaded",
    nameAscending: "File name A to Z",
    nameDescending: "File name Z to A",
    customOrder: "Custom order",
    invalidFile: "Choose one PDF, or one or more PNG, JPG, or JPEG images.",
    mixedFiles: "Upload one PDF or several images, not both together.",
    fileTooLarge: "These files are over the 100 MB upload limit.",
    tooManyFiles: "You can upload up to 100 pages. Remove some files and try again.",
  },

  upload: {
    input: "Choose files to upload",
    title: "Drop your manga pages here",
    browse: "or click to choose files",
    formats: "One PDF, or PNG, JPG, and JPEG images. Up to 100 MB in total.",
    coverTitle: "Drop a new cover here",
    coverFormats: "PNG, JPG, or JPEG. Up to 20 MB.",
    limitReached: "Upload limit reached",
    limitReachedDescription: (count: number, max: number) =>
      `${count} of ${max} files added`,
    pages: (count: number) => (count === 1 ? "1 page" : `${count} pages`),
    files: (count: number) => (count === 1 ? "1 file" : `${count} files`),
    page: (number: number) => `Page ${number}`,
    reorder: "Drag to reorder",
    reorderItem: (name: string) =>
      `Reorder ${name}. Drag, or use the up and down arrow keys.`,
    remove: "Remove file",
    removeItem: (name: string) => `Remove ${name}`,
    removing: "Removing file",
    removingItem: (name: string) => `Removing ${name}`,
    added: "File added",
    addedItem: (name: string) => `${name} added`,
    adding: (name: string) => `Adding ${name}`,
    failed: "Could not add this file",
    failedItem: (name: string) => `Could not add ${name}`,
    retry: "Try again",
    retryItem: (name: string) => `Try ${name} again`,
    preview: "Click to preview",
    previewItem: (name: string) => `Preview ${name}`,
    previewOf: (name: string) => `Preview of ${name}`,
    closePreview: "Close preview",
    openLink: (name: string) => `Open ${name}`,
    play: (name: string) => `Play ${name}`,
    pause: (name: string) => `Pause ${name}`,
    web: "Web",
  },

  status: {
    Reading: "Reading",
    "On-Hold": "On hold",
    Dropped: "Dropped",
    "Plan to Read": "Plan to read",
    Completed: "Completed",
  } satisfies Record<MangaStatus, string>,

  library: {
    heading: "Your library",
    subheading: "Every manga you have saved, in one place.",
    translateAdd: "Translate a manga",
    signedOutTitle: "Log in to see your library",
    signedOutDescription:
      "Log in or create an account to keep your translated manga together.",
    search: "Search manga",
    sort: "Sort by",
    nameAsc: "Name A to Z",
    nameDesc: "Name Z to A",
    newest: "Newest first",
    oldest: "Oldest first",
    mostPages: "Most pages",
    allStatuses: "All statuses",
    filterStatus: "Filter by status",
    view: "Library view",
    cards: "Cover view",
    table: "List view",
    empty: "Your library is empty",
    emptyDescription: "Translate a manga, then add it here to keep reading later.",
    emptySearch: "No manga match this search.",
    loading: "Loading your library",
    previous: "Previous page",
    next: "Next page",
    showing: (from: number, to: number, total: number) =>
      `Showing ${from} to ${to} of ${total}`,
    rows: "Manga per page",
    actionsFor: (title: string) => `Actions for ${title}`,
    details: "Details",
    edit: "Edit details",
    delete: "Delete manga",
    coverPreview: (title: string) => `View the cover of ${title}`,
    coverOf: (title: string) => `Cover of ${title}`,
    updateCover: "Change cover",
    mangaTitle: "Manga name",
    status: "Status",
    statusFor: (title: string) => `Status of ${title}`,
    editTitle: "Edit manga details",
    saveChanges: "Save changes",
    saving: "Saving",
    deleteTitle: "Delete this manga?",
    deleteDescription:
      "This permanently deletes the manga and its PDF from your library.",
    deleteWord: "DELETE",
    typeDelete: (word: string) => `Type ${word} to confirm`,
    confirmDelete: "Delete manga",
    deleting: "Deleting",
    cover: "Cover",
    name: "Name",
    pages: "Pages",
    fileSize: "File size",
    format: "Format",
    addedAt: "Added",
    updatedAt: "Last updated",
    lastRead: "Last read",
    notStarted: "Not started",
    progress: (page: number, total: number | null) =>
      total === null ? `Page ${page}` : `Page ${page} of ${total}`,
    startReading: "Start reading",
    resume: "Continue reading",
    reader: "Manga reader",
    noRows: "No manga match this search.",
  },

  reader: {
    page: "Page",
    of: "of",
    next: "Next page",
    previous: "Previous page",
    retry: "Try again",
    opening: "Loading page",
    pageLoadError: "This page could not be loaded.",
    close: "Close reader",
    enterFullscreen: "Enter full screen",
    exitFullscreen: "Exit full screen",
    reader: "Manga reader",
    displayMode: "Reading settings",
    layout: "Layout",
    singlePage: "Single page",
    continuous: "Continuous scroll",
    readingDirection: "Reading direction",
    rightToLeft: "Right to left",
    leftToRight: "Left to right",
    pageSizing: "Page size",
    fitHeight: "Fit height",
    fitWidth: "Fit width",
    zoom: "Zoom",
    doublePage: "Two-page spread",
    spread: "Spread",
    firstPageOffset: "Show the first page alone",
    details: "Details",
    edit: "Edit details",
    delete: "Delete manga",
    more: "More actions",
  },

  auth: {
    loginTitle: "Log in to KAI",
    loginDescription: "Open your library and keep reading where you stopped.",
    loginSubmit: "Log in",
    loggingIn: "Logging in",
    loggedIn: "Logged in",
    loginFailed: "The email or password is incorrect.",
    noAccount: "No account yet?",
    registerTitle: "Create your KAI account",
    registerDescription: "Save translated manga and your reading progress.",
    registerSubmit: "Create account",
    creatingAccount: "Creating account",
    accountCreated: "Account created",
    registerFailed: "The account could not be created. Try again.",
    haveAccount: "Already have an account?",
    name: "Username",
    namePlaceholder: "The name shown in your account",
    email: "Email",
    emailPlaceholder: "you@example.com",
    password: "Password",
    passwordPlaceholder: "Enter your password",
    newPasswordPlaceholder: "At least 8 characters",
    confirmPassword: "Confirm password",
    confirmPasswordPlaceholder: "Enter your password again",
    showPassword: "Show password",
    hidePassword: "Hide password",
    nameRequired: "Enter a username.",
    emailRequired: "Enter your email.",
    emailInvalid: "Enter a valid email address, like you@example.com.",
    passwordRequired: "Enter your password.",
    passwordChoose: "Choose a password.",
    passwordTooShort: (length: number) => `Use at least ${length} characters.`,
    confirmRequired: "Enter your password again.",
    confirmMismatch: "The two passwords are different.",
    strength: "Password strength",
    strengthLabels: ["Too short", "Weak", "Fair", "Good", "Strong"],
  },

  notFound: {
    title: "This page does not exist",
    description: "The link may be wrong, or the page may have been removed.",
    home: "Go to the translate page",
  },

  toast: {
    dismiss: "Dismiss notification",
  },

  /**
   * Messages the server sends in English, keyed by their exact text. English
   * rewrites the terse ones; everything else passes through unchanged.
   */
  server: {
    "Invalid credentials": "The email or password is incorrect.",
  } as Record<string, string>,
};

export type Copy = typeof EN;

const ID: Copy = {
  common: {
    cancel: "Batal",
    close: "Tutup",
    tryAgain: "Coba lagi",
    genericError: "Terjadi kesalahan. Coba lagi.",
    requestFailed: (status) =>
      `Server tidak dapat menyelesaikan permintaan ini (galat ${status}). Coba lagi.`,
  },

  nav: {
    home: "Beranda KAI",
    main: "Navigasi utama",
    menu: "Menu navigasi",
    openMenu: "Buka menu",
    closeMenu: "Tutup menu",
    translate: "Terjemahkan",
    library: "Perpustakaan",
    logIn: "Masuk",
    signUp: "Daftar",
    logOut: "Keluar",
    account: "Akun",
    language: "Bahasa",
    languageEnglish: "Inggris",
    languageIndonesian: "Indonesia",
    appearance: "Tampilan",
    switchToLight: "Ganti ke mode terang",
    switchToDark: "Ganti ke mode gelap",
    scrollTabsLeft: "Gulir ke kiri",
    scrollTabsRight: "Gulir ke kanan",
  },

  translate: {
    headline: "Baca manga Jepang dalam bahasa Indonesia.",
    description:
      "Unggah satu PDF, atau gambar halaman PNG, JPG, dan JPEG. KAI menemukan balon dialog, menerjemahkan teks Jepangnya, lalu mengembalikan PDF yang bisa kamu baca dalam bahasa Indonesia.",
    directionSummary: "Menerjemahkan dari bahasa Jepang ke bahasa Indonesia",
    from: "Dari",
    to: "Ke",
    sourceLanguage: "Bahasa Jepang",
    sourceLanguageNative: "日本語",
    targetLanguage: "",
    targetLanguageNative: "Bahasa Indonesia",
    translate: "Terjemahkan ke bahasa Indonesia",
    translating: "Menerjemahkan",
    completed: "Selesai diterjemahkan",
    toastLoading: "Menerjemahkan bahasa Jepang ke bahasa Indonesia",
    toastReady: "Terjemahan sudah siap",
    toastReadyDescription:
      "Periksa halamannya, lalu tambahkan manga ke perpustakaanmu.",
    filesCount: (count) => `${count} berkas`,
    previewTitle: "Manga terjemahan",
    previewDescription:
      "Periksa halamannya sebelum menambahkannya ke perpustakaan.",
    addToLibrary: "Tambahkan ke perpustakaan",
    addedToLibrary: "Sudah ditambahkan",
    addTitle: "Tambahkan manga ke perpustakaan",
    mangaName: "Nama manga",
    status: "Status",
    saveManga: "Simpan manga",
    savingManga: "Menyimpan",
    mangaAdded: "Manga ditambahkan ke perpustakaan",
    loginRequired: "Masuk untuk menambahkan manga ke perpustakaan.",
    imageOrder: "Urutan halaman",
    uploadOrder: "Sesuai unggahan",
    nameAscending: "Nama berkas A ke Z",
    nameDescending: "Nama berkas Z ke A",
    customOrder: "Urutan sendiri",
    invalidFile: "Pilih satu PDF, atau satu atau beberapa gambar PNG, JPG, atau JPEG.",
    mixedFiles: "Unggah satu PDF atau beberapa gambar, jangan keduanya sekaligus.",
    fileTooLarge: "Berkas ini melebihi batas unggahan 100 MB.",
    tooManyFiles:
      "Kamu bisa mengunggah sampai 100 halaman. Hapus beberapa berkas, lalu coba lagi.",
  },

  upload: {
    input: "Pilih berkas untuk diunggah",
    title: "Letakkan halaman manga di sini",
    browse: "atau klik untuk memilih berkas",
    formats: "Satu PDF, atau gambar PNG, JPG, dan JPEG. Maksimal total 100 MB.",
    coverTitle: "Letakkan sampul baru di sini",
    coverFormats: "PNG, JPG, atau JPEG. Maksimal 20 MB.",
    limitReached: "Batas unggahan tercapai",
    limitReachedDescription: (count, max) =>
      `${count} dari ${max} berkas ditambahkan`,
    pages: (count) => `${count} halaman`,
    files: (count) => `${count} berkas`,
    page: (number) => `Halaman ${number}`,
    reorder: "Seret untuk mengurutkan",
    reorderItem: (name) =>
      `Urutkan ${name}. Seret, atau gunakan tombol panah atas dan bawah.`,
    remove: "Hapus berkas",
    removeItem: (name) => `Hapus ${name}`,
    removing: "Menghapus berkas",
    removingItem: (name) => `Menghapus ${name}`,
    added: "Berkas ditambahkan",
    addedItem: (name) => `${name} ditambahkan`,
    adding: (name) => `Menambahkan ${name}`,
    failed: "Berkas ini tidak dapat ditambahkan",
    failedItem: (name) => `${name} tidak dapat ditambahkan`,
    retry: "Coba lagi",
    retryItem: (name) => `Coba lagi ${name}`,
    preview: "Klik untuk melihat",
    previewItem: (name) => `Lihat ${name}`,
    previewOf: (name) => `Pratinjau ${name}`,
    closePreview: "Tutup pratinjau",
    openLink: (name) => `Buka ${name}`,
    play: (name) => `Putar ${name}`,
    pause: (name) => `Jeda ${name}`,
    web: "Web",
  },

  status: {
    Reading: "Sedang dibaca",
    "On-Hold": "Ditunda",
    Dropped: "Berhenti dibaca",
    "Plan to Read": "Ingin dibaca",
    Completed: "Selesai",
  },

  library: {
    heading: "Perpustakaanmu",
    subheading: "Semua manga yang kamu simpan, di satu tempat.",
    translateAdd: "Terjemahkan manga",
    signedOutTitle: "Masuk untuk melihat perpustakaanmu",
    signedOutDescription:
      "Masuk atau buat akun untuk menyimpan manga terjemahanmu di satu tempat.",
    search: "Cari manga",
    sort: "Urutkan",
    nameAsc: "Nama A ke Z",
    nameDesc: "Nama Z ke A",
    newest: "Terbaru",
    oldest: "Terlama",
    mostPages: "Halaman terbanyak",
    allStatuses: "Semua status",
    filterStatus: "Saring menurut status",
    view: "Tampilan perpustakaan",
    cards: "Tampilan sampul",
    table: "Tampilan daftar",
    empty: "Perpustakaanmu masih kosong",
    emptyDescription:
      "Terjemahkan manga, lalu tambahkan ke sini untuk dibaca lagi nanti.",
    emptySearch: "Tidak ada manga yang cocok dengan pencarian ini.",
    loading: "Memuat perpustakaan",
    previous: "Halaman sebelumnya",
    next: "Halaman berikutnya",
    showing: (from, to, total) => `Menampilkan ${from} sampai ${to} dari ${total}`,
    rows: "Manga per halaman",
    actionsFor: (title) => `Aksi untuk ${title}`,
    details: "Detail",
    edit: "Ubah detail",
    delete: "Hapus manga",
    coverPreview: (title) => `Lihat sampul ${title}`,
    coverOf: (title) => `Sampul ${title}`,
    updateCover: "Ganti sampul",
    mangaTitle: "Nama manga",
    status: "Status",
    statusFor: (title) => `Status ${title}`,
    editTitle: "Ubah detail manga",
    saveChanges: "Simpan perubahan",
    saving: "Menyimpan",
    deleteTitle: "Hapus manga ini?",
    deleteDescription:
      "Manga dan PDF-nya akan dihapus permanen dari perpustakaanmu.",
    deleteWord: "HAPUS",
    typeDelete: (word) => `Ketik ${word} untuk konfirmasi`,
    confirmDelete: "Hapus manga",
    deleting: "Menghapus",
    cover: "Sampul",
    name: "Nama",
    pages: "Halaman",
    fileSize: "Ukuran berkas",
    format: "Format",
    addedAt: "Ditambahkan",
    updatedAt: "Terakhir diubah",
    lastRead: "Terakhir dibaca",
    notStarted: "Belum dibaca",
    progress: (page, total) =>
      total === null ? `Halaman ${page}` : `Halaman ${page} dari ${total}`,
    startReading: "Mulai membaca",
    resume: "Lanjutkan membaca",
    reader: "Pembaca manga",
    noRows: "Tidak ada manga yang cocok dengan pencarian ini.",
  },

  reader: {
    page: "Halaman",
    of: "dari",
    next: "Halaman berikutnya",
    previous: "Halaman sebelumnya",
    retry: "Coba lagi",
    opening: "Memuat halaman",
    pageLoadError: "Halaman ini tidak dapat dimuat.",
    close: "Tutup pembaca",
    enterFullscreen: "Buka layar penuh",
    exitFullscreen: "Keluar dari layar penuh",
    reader: "Pembaca manga",
    displayMode: "Pengaturan membaca",
    layout: "Tata letak",
    singlePage: "Satu halaman",
    continuous: "Gulir terus",
    readingDirection: "Arah membaca",
    rightToLeft: "Kanan ke kiri",
    leftToRight: "Kiri ke kanan",
    pageSizing: "Ukuran halaman",
    fitHeight: "Sesuaikan tinggi",
    fitWidth: "Sesuaikan lebar",
    zoom: "Perbesaran",
    doublePage: "Dua halaman",
    spread: "Halaman ganda",
    firstPageOffset: "Tampilkan halaman pertama sendiri",
    details: "Detail",
    edit: "Ubah detail",
    delete: "Hapus manga",
    more: "Aksi lainnya",
  },

  auth: {
    loginTitle: "Masuk ke KAI",
    loginDescription: "Buka perpustakaanmu dan lanjutkan membaca dari halaman terakhir.",
    loginSubmit: "Masuk",
    loggingIn: "Sedang masuk",
    loggedIn: "Berhasil masuk",
    loginFailed: "Email atau kata sandi salah.",
    noAccount: "Belum punya akun?",
    registerTitle: "Buat akun KAI",
    registerDescription: "Simpan manga terjemahan dan progres membacamu.",
    registerSubmit: "Buat akun",
    creatingAccount: "Membuat akun",
    accountCreated: "Akun dibuat",
    registerFailed: "Akun tidak dapat dibuat. Coba lagi.",
    haveAccount: "Sudah punya akun?",
    name: "Nama pengguna",
    namePlaceholder: "Nama yang tampil di akunmu",
    email: "Email",
    emailPlaceholder: "kamu@contoh.com",
    password: "Kata sandi",
    passwordPlaceholder: "Masukkan kata sandi",
    newPasswordPlaceholder: "Minimal 8 karakter",
    confirmPassword: "Konfirmasi kata sandi",
    confirmPasswordPlaceholder: "Masukkan kata sandi sekali lagi",
    showPassword: "Tampilkan kata sandi",
    hidePassword: "Sembunyikan kata sandi",
    nameRequired: "Masukkan nama pengguna.",
    emailRequired: "Masukkan email.",
    emailInvalid: "Masukkan alamat email yang benar, seperti kamu@contoh.com.",
    passwordRequired: "Masukkan kata sandi.",
    passwordChoose: "Buat kata sandi.",
    passwordTooShort: (length) => `Gunakan minimal ${length} karakter.`,
    confirmRequired: "Masukkan kata sandi sekali lagi.",
    confirmMismatch: "Kedua kata sandi tidak sama.",
    strength: "Kekuatan kata sandi",
    strengthLabels: ["Terlalu pendek", "Lemah", "Cukup", "Baik", "Kuat"],
  },

  notFound: {
    title: "Halaman ini tidak ada",
    description: "Tautannya mungkin salah, atau halamannya sudah dihapus.",
    home: "Ke halaman terjemahkan",
  },

  toast: {
    dismiss: "Tutup notifikasi",
  },

  server: {
    "Invalid credentials": "Email atau kata sandi salah.",
    "Username already exists": "Nama pengguna ini sudah dipakai.",
    "Email already registered": "Email ini sudah terdaftar.",
    "Missing required fields: username, email, password":
      "Isi nama pengguna, email, dan kata sandi.",
    "Missing email": "Masukkan email.",
    "Missing password": "Masukkan kata sandi.",
    "Manga not found or unauthorized access":
      "Manga ini tidak ditemukan di perpustakaanmu.",
    "Page number is outside this manga.": "Nomor halaman ini tidak ada di manga ini.",
    "last_read_page must be a valid page in this manga.":
      "Nomor halaman ini tidak ada di manga ini.",
    "Upload one PDF or multiple image files, not a combination.":
      "Unggah satu PDF atau beberapa gambar, jangan keduanya sekaligus.",
    "Unable to prepare the manga preview.": "Pratinjau manga tidak dapat disiapkan.",
    "Unable to compile the uploaded manga images.":
      "Gambar yang diunggah tidak dapat digabung menjadi manga.",
    "Unable to combine the uploaded manga files.":
      "Berkas yang diunggah tidak dapat digabung.",
    "Title is required": "Masukkan nama manga.",
    "Title cannot be empty": "Masukkan nama manga.",
    "This manga page could not be rendered.": "Halaman manga ini tidak dapat ditampilkan.",
    "The uploaded images do not contain any pages.":
      "Gambar yang diunggah tidak berisi halaman.",
    "The uploaded files do not contain any pages.":
      "Berkas yang diunggah tidak berisi halaman.",
    "The uploaded file does not contain any pages.":
      "Berkas yang diunggah tidak berisi halaman.",
    "Password-protected PDFs are not supported.":
      "PDF yang dilindungi kata sandi tidak didukung.",
    "The tagger model is not available on the server.":
      "Model pengenal adegan belum tersedia di server.",
    "The speaker attribution model is not available on the server.":
      "Model pengenal pembicara belum tersedia di server.",
    "The inpainting model is not available on the server.":
      "Model penghapus teks belum tersedia di server.",
    "The detection model is not available on the server.":
      "Model pendeteksi balon belum tersedia di server.",
    "The OCR model is not available on the server.":
      "Model pembaca teks belum tersedia di server.",
    "The translation model is not available on the server.":
      "Model penerjemah belum tersedia di server.",
    "The translation API's daily quota is used up; try again later.":
      "Kuota harian layanan penerjemah sudah habis. Coba lagi nanti.",
    "Only PNG, JPG, and JPEG images can be combined.":
      "Hanya gambar PNG, JPG, dan JPEG yang dapat digabung.",
    "No file uploaded": "Belum ada berkas yang diunggah.",
    "No file provided": "Belum ada berkas yang diunggah.",
    "File size exceeds the maximum allowed limit of 100 MB.":
      "Ukuran berkas melebihi batas 100 MB.",
    "Choose a PNG or JPG cover image.": "Pilih gambar sampul PNG atau JPG.",
    "Could not render this page.": "Halaman ini tidak dapat ditampilkan.",
  },
};

export const translateCopy: Record<Language, Copy> = { EN, ID };

const REQUEST_FAILED = /^Request failed \((\d+)/;
const INVALID_FORMAT = /^Invalid file format\./;

/**
 * Turns a thrown error into a message in the reader's language. Server
 * messages arrive in English; known ones are looked up in `server`, the rest
 * are shown as sent so nothing is hidden from the reader.
 */
export function localizeError(
  error: unknown,
  language: Language,
  fallback?: string,
): string {
  const copy = translateCopy[language];
  const message = error instanceof Error ? error.message : "";
  if (!message) return fallback ?? copy.common.genericError;

  const known = copy.server[message];
  if (known) return known;

  const failed = REQUEST_FAILED.exec(message);
  if (failed) return copy.common.requestFailed(Number(failed[1]));
  if (INVALID_FORMAT.test(message)) return copy.translate.invalidFile;
  if (message === "Failed to fetch" || message.startsWith("NetworkError")) {
    return fallback ?? copy.common.genericError;
  }
  return message;
}
