# KAI frontend

KAI is a manga translation interface built with Next.js. By default, the Next.js server proxies API requests to the Flask backend at `http://localhost:5000`.

Set `API_SERVER_URL` in the frontend environment to use another backend origin:

```env
API_SERVER_URL=http://localhost:5000
```

## Getting started

Install dependencies and start the development server:

```bash
npm install
npm run dev
```

The Flask API must be running for login, registration, translation, and library requests to work.
