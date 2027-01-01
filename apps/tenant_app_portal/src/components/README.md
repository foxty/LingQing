# Tenant portal components

| Folder | Use |
| --- | --- |
| `ui/` | shadcn/Radix primitives (no feature logic; CLI-friendly) |
| `layout/` | App chrome: layout, sidebar, brand, locale |
| `shared/` | Product building blocks reused across routes (toolbars, forms, dialogs) |
| `<feature>/` | Domain UI (`chat/`, `knowledge-base/`, …) |

New cross-route UI → `shared/` or `layout/`, not the `components/` root.

Import examples: `@/components/ui/button`, `@/components/layout/Layout`, `@/components/shared/EmptyState`.