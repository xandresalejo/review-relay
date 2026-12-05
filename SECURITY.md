# Security

## Reporting

Please don't open a public issue for security problems. Email andresaguila2025@fau.edu with the details.

## What the prototype does to stay safe

| Concern | How it's handled |
|---|---|
| Secrets | API key and owner password live in `.env`, which git ignores. Errors from the Claude API never include the key. |
| Owner screen | Login required. Session cookie is `HttpOnly` and `SameSite=Strict`. Password compared in constant time. |
| AI output | Must be exactly four fields. Anything extra is blocked and logged (NFR-02). AI output is never shown on the public site. |
| Privacy | Reviewer names are never sent to the AI. Only public review fields are stored. All test data is synthetic. |
| Website | The widget inserts review text with `textContent`, so review text can't inject HTML or scripts. |

## Known gaps (prototype only)

- Runs on `127.0.0.1` over plain HTTP. A real deployment needs HTTPS.
- One shared owner password, no accounts or rate limiting on login.
- Sessions are kept in memory, so restarting the app logs you out.
- The Google connection is not built yet, so no Google credentials are stored. When it is, the OAuth token must be stored encrypted (NFR-05).
