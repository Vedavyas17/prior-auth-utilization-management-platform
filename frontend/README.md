# Frontend

React 19 + TypeScript (strict) + Vite. The browser calls `/api/*`; Vite forwards it to the FastAPI service on :8100, so there is no CORS to configure. Run through the root `Makefile` (`make ui`) or `npm run dev` here.

```
frontend/src/
├── main.tsx, App.tsx          entry point and the shell (top bar, home screen, portal pickers)
├── constants.ts               every fixed value: labels, option lists, storage key, API prefix
├── api/
│   ├── client.ts              the ONLY module that uses fetch (token handling, errors, PDF / file downloads)
│   └── types.ts               shapes of the API's JSON
├── hooks/useLoad.ts           data loading and refresh-on-focus
├── (public/favicon.png)       the starburst, as the browser-tab icon
├── assets/background.webp     page background (behind every screen; the footer copyright is in App.tsx / constants.ts)
├── lib/format.ts              small pure helpers (dates, labels, query strings)
├── components/                shared UI: ui (tabs, cards, fields, toasts), feedback, badges, letters, CaseTable, CaseDetail
├── features/
│   ├── auth/                  portals config and the sign-in form
│   ├── provider/              Provider portal and the 4-step Wizard
│   ├── reviewer/              Reviewer portal and the case page with the decision panel
│   ├── admin/                 Admin portal, case page, deliveries, support
│   └── registry/              facilities, physicians, members: provider forms and admin screens
└── styles/styles.css          design tokens and component styles
```

## Conventions

- **Feature folders** hold screens; anything used by more than one feature lives in `components/`, `hooks/` or `lib/`.
- **Named exports** only (no default exports), one main component per file where practical.
- **No fetch outside `api/client.ts`.** Components call `api<T>(path)`; types come from `api/types.ts`.
- **No magic values in components:** option lists, labels and keys come from `constants.ts`.
- **Tooling:** `npm run lint` (ESLint: TypeScript, React hooks, import order), `npm run format` (Prettier, 120 columns), `npm run typecheck` (strict, no unused locals or parameters), `npm run build`. `make lint` runs all of them.
- **Security:** the session token is kept in `localStorage` for this demo; production should use an httpOnly cookie.
