# Tenant portal components

| Folder | Use |
| --- | --- |
| `ui/` | shadcn/Radix primitives (no feature logic; CLI-friendly) |
| `layout/` | App chrome: layout, sidebar, brand, locale |
| `shared/` | Product building blocks reused across routes (toolbars, forms, dialogs) |
| `<feature>/` | Domain UI (`chat/`, `knowledge-base/`, `settings/`, `integration/`, …) |

Feature folders include `data-assets/`, `settings/` (settings chrome only: shells, sections, toolbars), `skills/`, `integration/` (OAuth, per-user connection panels, credential list cells), and `api-connector/auth-configs/`. Cross-cutting pieces: `shared/ResourceAclShareDialog.tsx`, `shared/TagBindingsDialog.tsx`, `shared/TagChips.tsx`, `shared/TenantUserFilterCombobox.tsx`, `shared/SensitiveCredentialField.tsx`, `shared/ConnectionTestFeedback.tsx`; credential row action helpers in `lib/integrationCredentialsUi.ts` (keep `shared/` from importing `integration/`).

New cross-route UI → `shared/` or `layout/`, not the `components/` root.

Import examples: `@/components/ui/button`, `@/components/layout/Layout`, `@/components/shared/EmptyState`.