# Security

[Česky](SECURITY.cs.md)

Sousto is meant to run on your own computer for you and a few people you trust. This page
describes what the code does to protect the data, what it does not, and what you should do.

## What the code does

- **Access gate.** Without the site password every request except the gate page is refused
  (signed cookie: HttpOnly, SameSite=Strict, Secure over HTTPS, 30 days).
- **Accounts.** Passwords use PBKDF2-SHA256 with a salt and 600,000 iterations and are compared
  in constant time. Older hashes are upgraded at the next login. Unknown user names get a dummy
  hash so timing does not reveal which accounts exist.
- **Sessions.** The database stores only a fingerprint of the token. Sessions last 90 days, at most
  9 devices per account. Changing the password or enabling 2FA signs out the other devices. The
  token travels in a header, not in a cookie, so there is no CSRF exposure.
- **Two-factor authentication (optional).** TOTP (RFC 6238) with replay protection, rate limiting
  and 8 single-use recovery codes stored only as hashes.
- **Google sign-in (optional).** The ID token is verified on the server: RS256 signature, issuer,
  audience, expiry, verified e-mail and a single-use nonce bound to the purpose and the user.
  `GOOGLE_ALLOWED_EMAILS` restricts which accounts may sign in. See [GOOGLE_LOGIN.md](GOOGLE_LOGIN.md).
- **Secrets at rest.** AI API keys and 2FA secrets are encrypted with Fernet. The key is
  `SECRET_KEY` or the generated `.secret_key` file.
- **AI provider URLs.** Only HTTPS to a public IP address. Checked when saved and on every call;
  redirects are disabled. This blocks requests to your home network, localhost and cloud metadata.
- **Uploads.** Size and pixel limits; every image is re-encoded, which drops metadata and
  malformed content.
- **Output.** SQL is parameterised. Data from the database and from the internet is escaped before
  it is put into HTML. CSV export neutralises cells that start with `=`, `+`, `-` or `@`.
- **Headers.** CSP, `nosniff`, HSTS, COOP, Permissions-Policy, no caching for the API, API docs disabled.
- **Backup and restore.** The export never contains passwords, AI keys, 2FA secrets or sessions. The import adds data to
  your own account only, checks every item like a normal entry (invalid ones are skipped and counted), ignores ids and
  user ids in the file, deletes nothing, and is limited to 6 attempts per 15 minutes and 60 MB.
- **Audit log.** `security.log` records failed gate and login attempts without secrets.

## Known limitations

- The CSP allows inline scripts, because the frontend is a single file. The protection is that all
  data is escaped and no third-party script is loaded.
- Attempt limits are kept in memory (reset on restart). After 8 wrong attempts from one address for one
  user name, or 30 wrong attempts for that name from anywhere, further attempts are refused for 15 minutes.
  So someone who knows your user name can lock you out of login for 15 minutes. They gain no data.
- There is a very narrow DNS rebinding window for provider URLs (the check is repeated on every
  call, and the attacker would need an account and the site password).
- A signed-in user can send an upload or an import without a `Content-Length` header and use temporary disk space or memory.
- Signing in with Google skips Sousto's own 2FA, because Google's account security is trusted.
  If you want the stricter mode, do not link Google to accounts that use 2FA.
- The server sends no e-mail, so there is no e-mail password reset. Recovery is through a linked
  Google account or `python reset_password.py`.
- Whether Tailscale Funnel passes the visitor's real IP is unverified. Check `security.log`: if
  every line says `ip=127.0.0.1`, attempt limits are shared by all visitors.

## What you should do

1. After you have created your accounts, set `REGISTRATION=closed` in `.env` and restart.
2. Use a site password of at least 16 characters that you do not use anywhere else.
3. Back up `data.db` **and** `.secret_key` (`tools/backup.py` does it, and `tools/install-windows.ps1` schedules it every night).
   Without the key the AI keys and 2FA secrets cannot be read.
4. Run the server as a normal user, never as an administrator or SYSTEM, and keep the operating
   system and your tunnel software up to date.
5. Update the libraries now and then: `pip install -U -r requirements.txt`, then restart.
6. Look at `security.log` from time to time. Many `gate_fail` or `login_fail` lines mean someone is guessing.
7. Turn on 2FA (Profile) and store the recovery codes somewhere other than your phone.
8. Keep uvicorn on `127.0.0.1` and publish only through a tunnel. See [HOSTING.md](HOSTING.md).

## Reporting a problem

Please report vulnerabilities privately: on the repository's Security tab use "Report a vulnerability"
(if it is enabled), otherwise open an issue that says only that you have a security report, without details.
