# vibe-usage

Loopback HTTP quota source for the Mistral Vibe monthly allowance. T3 polls
`GET http://127.0.0.1:8794/v1/quota`. The process binds `127.0.0.1` only.

`usedPercent` is `vibe_budget.usage_percentage` (a float, or a float sent as
a string), clamped to 0..100. `resetsAt` is `vibe_budget.reset_at`. A null
`vibe_budget` is HTTP 502. Upstream 401 and 403 are 502. Upstream 429 is 503.
A missing key file is 500 `missing token MISTRAL_USAGE_API_KEY`. A timeout is
504. Response bodies do not contain the key. Successful responses are cached
for 60 seconds.

## Token

`MISTRAL_USAGE_API_KEY`, one raw line, mode 0600, owned by the user:

`$HOME/.config/digithings/secrets/MISTRAL_USAGE_API_KEY.env`

`scripts/dt-secrets` maps that name in `TOKEN_FILES`. This change does not
create the file and does not read a value that is already there.

## launchd

`ai.digithings.vibe-usage.plist` is a template. Replace `__DIGITHINGS_ROOT__`
and `__HOME__` before copying it to `~/Library/LaunchAgents/`. Loading
`ai.digithings.vibe-usage` waits for a separate confirm. Do not `launchctl`
load or bootstrap it from this pull request.

## T3

When the agent is running, add an HTTP source in the local environment
(Settings > Providers > Usage providers > Add HTTP source):

- URL `http://127.0.0.1:8794/v1/quota`
- no bearer token
- label `Mistral Vibe`
- enabled

That settings change waits for a separate confirm. Do not write T3's sqlite
database by hand.
