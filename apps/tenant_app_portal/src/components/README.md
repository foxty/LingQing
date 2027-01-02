# Tenant portal components

| Folder | Use |
| --- | --- |
| `ui/` | shadcn/Radix primitives (no feature logic; CLI-friendly) |
| `layout/` | App chrome: layout, sidebar, brand, locale |
| `shared/` | Product building blocks reused across routes (toolbars, forms, dialogs) |
| `<feature>/` | Domain UI (`chat/`, `knowledge-base/`, `settings/`, `integration/`, …) |

Feature folders include `data-assets/`, `settings/` (settings chrome: shells, sections, toolbars; `settings/users/` tenant-user admin; `settings/usage/` metrics widgets), `skills/`, `integration/` (OAuth, per-user connection panels, credential list cells), and `api-connector/auth-configs/`. Cross-cutting pieces: `shared/ResourceAclShareDialog.tsx`, `shared/TagBindingsDialog.tsx`, `shared/TagChips.tsx`, `shared/TenantUserFilterCombobox.tsx`, `shared/SensitiveCredentialField.tsx`, `shared/ConnectionTestFeedback.tsx`; credential row action helpers in `lib/integrationCredentialsUi.ts` (keep `shared/` from importing `integration/`).

Route-level settings tabs live under `src/pages/settings/` (imported from `App.tsx`). Token/storage usage widgets live under `components/settings/usage/` (settings tab + agent usage panel).

New cross-route UI → `shared/` or `layout/`, not the `components/` root. ESLint errors on new `src/components/*.{ts,tsx}` at the root.

Import examples: `@/components/ui/button`, `@/components/layout/Layout`, `@/components/shared/EmptyState`.