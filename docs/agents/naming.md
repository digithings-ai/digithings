# Naming — Digi modules

Every Digi product, module, package and service name is **always lowercase** in prose, docs, agent
instructions, commit messages and PR text — including the first word of a sentence or a heading.

| Correct | Incorrect (do not use) |
|---|---|
| digithings | a capital D with a capital T in the same word; a capital D with the rest lowercase; a space between the two halves |
| digichat | DigiChat, Digichat |
| digivault | DigiVault, Digivault |
| digigraph | DigiGraph, Digigraph |
| digiquant | DigiQuant, Digiquant |
| digisearch | DigiSearch, Digisearch |
| digikey | DigiKey, Digikey |
| digitrace | DigiTrace, Digitrace |
| digibot | DigiBot, Digibot |
| digibase | DigiBase, Digibase |
| digiskills | DigiSkills, Digiskills |
| digiweb | DigiWeb, Digiweb |
| digillm | DigiLLM, Digillm |
| digifetch | DigiFetch, Digifetch |

The same rule covers any future module (`digiball`, `digicraft`, …): `digi` plus a lowercase rest,
no space, no CamelCase in prose.

**Exception — code identifiers only.** Language-idiomatic symbols keep their language's casing:
TypeScript and React `DigiChatSession`, `requireDigiChatAuth()`, Python `DigiAuthMiddleware`, HTTP
header literals such as `X-Digichat-Session`. Do not "fix" those to lowercase, and do not invent
CamelCase product names in docs to match them.

Wrong vocabulary causes routing mistakes — the wrong component folder, the wrong component `AGENTS.md`,
the wrong package name. When in doubt, match the directory name or the package name (PyPI or npm).
