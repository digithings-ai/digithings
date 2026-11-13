# Objective: remote

**Goal:** when the developer drives sessions from a phone (T3 Code, Claude Code, OpenCode, or
similar) against this machine, they can open the same localhost apps the desktop would. Digidev
does not become a VPN product — it asks, recommends Tailscale, and prints exact next commands.

## Evidence

- `digidev survey ROOT` and the developer's own words: sessions from a phone, or wanting to preview
  `localhost` UIs away from the desk.
- Whether `tailscale` is on `PATH`, and whether `tailscale status` reports a logged-in node (run only
  with approval; never capture auth keys into the store).
- Which apps bind `127.0.0.1` today (dev servers, digichat, forge UI, previews). Digidev lists ports
  the developer names; it does not port-scan.

## Ask

- Set up Tailscale (or equivalent) so your phone can reach this machine's localhost apps? Default: yes if you already work from a phone; else no — skip.
- Is Tailscale already installed and logged in on this Mac and on the phone? Default: no until `tailscale status` (with your OK) says otherwise.
- Preferred reachability: MagicDNS / tailnet IP, or a serve/funnel URL for one app? Default: MagicDNS / IP to `http://<node>:<port>` — no public funnel unless you ask.

## May write

- An `answer` in the plan: `remote_access` = `tailscale` | `none`, optional `remote_node` hint the
  developer gave. Nothing else under `$HOME` for this objective.
- Optional repo hub line only if Found/Fix is already writing `AGENTS.md` and the developer wants
  "preview from phone via Tailscale" noted under Commands — never a secrets or auth key.

## Refuses

- Storing Tailscale auth keys, API keys, or `tailscale up` flags that embed credentials in
  `~/.digidev` or any repo file.
- Enabling Tailscale Funnel / public internet exposure without an explicit card that says public.
- Editing `/etc/hosts`, router config, or unrelated VPN clients.
- Claiming the phone can reach an app without a verified open URL or IP:port the developer confirmed.

## Consent

Print the exact install/login/serve commands as a short list, then a question card: run these
yourself (recommended) / skip remote for now / dig deeper on one app. Digidev does not run
`tailscale up` unless the card says to and the command contains no secret digidev would have to
mirror — prefer the developer pastes the auth step on the device UI.

## Done when

- `remote_access` is recorded as `tailscale` or `none` via an `answer` action (visible to `digidev log`).
- If `tailscale`: the developer confirmed from the phone that one named localhost app opens, or deferred that check on a card. No new `digidev verify` probe — confirmation is the card answer.
- If `none`: skipped with no leftover partial config; `digidev verify` on in-scope repos still exits 0 for unrelated checks.
