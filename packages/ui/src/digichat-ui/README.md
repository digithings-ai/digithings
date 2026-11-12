# `@digithings-ai/ui/digichat-ui`

Shared digichat CSS, slash helpers, brand marks, and transcript markdown re-exports. Source lives under `packages/ui/src/digichat-ui/`; publish as subpaths of `@digithings-ai/ui`.

| Entry | What |
|-------|------|
| `@digithings-ai/ui/digichat-ui` | `DigiChatMark`, slash-command helpers, transcript helpers |
| `@digithings-ai/ui/digichat-ui/styles/session.css` | `.dc-*` session grammar |
| `@digithings-ai/ui/digichat-ui/styles/cursor.css` | Caret and keyframe tokens |

```ts
import { DigiChatMark } from "@digithings-ai/ui/digichat-ui";
import "@digithings-ai/ui/digichat-ui/styles/session.css";
```

Tests: `npx vitest run src/digichat-ui` from `packages/ui`, or `npm run test --workspace @digithings-ai/ui`.
