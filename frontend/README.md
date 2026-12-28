# KAI frontend

The website of [KAI](../README.md), a Japanese to Indonesian manga translator. It is built with Next.js 16, React 19, TypeScript, and Tailwind CSS 4.

## Run it locally

The backend must be running first, because login, translation, and the library all use its API. Follow the [backend README](../backend/README.md) to start it on port 5000.

You need [Node.js](https://nodejs.org/) 22 or newer. From the `frontend` folder:

```bash
npm install
npm run dev
```

Open <http://localhost:3000>. The first start needs an internet connection, because Next.js downloads the fonts from Google Fonts.

### Use a different backend address

Requests to `/backend/*` are forwarded to `http://localhost:5000`. To use another address, create `frontend/.env.local` and restart the server:

```env
API_SERVER_URL=http://192.168.1.10:5000
```

For a production build, set it before running `npm run build`, because the address is saved in the build.

### Commands

| Command | What it does |
|---|---|
| `npm run dev` | Starts the development server with live reload |
| `npm run build` | Creates the production build |
| `npm run start` | Serves the production build on port 3000 |
| `npm run lint` | Checks the code with ESLint |

## Screens

### Translate (`/`)

Upload one PDF, or several PNG and JPG images, up to 100 MB in total. Images can be sorted by name or dragged into order. When the translation is ready, it opens in a preview, where you can check the pages and add the manga to your library.

![Upload box with two manga pages listed in reading order](../docs/screenshots/translate.jpg)

![Preview of the translated manga with an Add to library button](../docs/screenshots/result.jpg)

### Library (`/library`)

Shows every saved manga as covers or as a list, with search, sorting, and a reading status. A manga's title, status, and cover can be edited. You need to be logged in.

![Library shown as covers](../docs/screenshots/library.jpg)

![Library shown as a list](../docs/screenshots/library-list.jpg)

### Reader

Opens from the library and remembers the last page read. You can choose a single page, a two-page spread, or continuous scroll; read right to left or left to right; and adjust the brightness and colors. The arrow keys turn the page.

![Reader with its settings open](../docs/screenshots/reader.jpg)

### Dark theme, Indonesian, and mobile

The theme and the interface language (Indonesian or English) can be switched from any page.

![Library in the dark theme](../docs/screenshots/library-dark.jpg)

<img src="../docs/screenshots/mobile.jpg" alt="Library and menu on a phone, in Indonesian" width="480">

The accounts pages are `/login` and `/register`.

## Code structure

```
src/
├── app/                      pages: translate, library, login, register, 404
├── components/
│   ├── app-header.tsx        navigation, language and theme switches, account menu
│   ├── language-provider.tsx current interface language
│   ├── library/              library page, reader, and PDF preview
│   ├── motion/               animated components: upload box, dialogs, table, toasts, forms
│   └── ui/                   basic button and input
└── lib/
    ├── api.ts                requests to the backend, including the translation job
    ├── auth.ts               login session kept in the browser
    ├── translate-copy.ts     every interface text in Indonesian and English
    └── hooks/                shared React hooks
```

`next.config.ts` forwards `/backend/*` to the Flask API. It also raises two Next.js proxy limits that would otherwise break translations: the 30-second timeout and the 10 MB upload size.

To add or change interface text, edit `src/lib/translate-copy.ts` and fill in both languages.

## Troubleshooting

| Problem | What to do |
|---|---|
| Login, translation, or the library shows a connection error | Check that the backend is running and that `API_SERVER_URL` is right. |
| The build fails while downloading fonts | Connect to the internet and run the command again. |
| Port 3000 is in use | Run `npm run dev -- --port 3001`, then open that port instead. |

The manga in the screenshots is from the [OpenMantra dataset](../README.md#credits).
