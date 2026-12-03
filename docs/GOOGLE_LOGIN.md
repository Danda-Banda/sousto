# Sign in with Google (optional)

[Česky](GOOGLE_LOGIN.cs.md)

One-time setup, free, no payment card needed. Without `GOOGLE_CLIENT_ID` in `.env` the button is
simply not shown and everything works with passwords.

## Setup

1. Open <https://console.cloud.google.com> and sign in. Create a new project (for example "Sousto").
2. Go to **APIs & Services > OAuth consent screen** (or **Google Auth Platform**):
   - User type: External. App name: Sousto. Support e-mail and contact: your e-mail.
   - Leave the status on **Testing** and add the e-mail addresses that should be able to sign in
     under **Test users**.
3. Go to **APIs & Services > Credentials > Create credentials > OAuth client ID**:
   - Application type: Web application. Name: Sousto.
   - **Authorized JavaScript origins:** the address you open the app on, exactly as in the browser,
     with https and no trailing slash, for example `https://your-machine.your-tailnet.ts.net`.
     Add `http://localhost:8000` only if you also use it locally.
   - **Authorized redirect URIs:** leave empty.
   - Create, then copy the **Client ID** (it ends in `.apps.googleusercontent.com`). You do not
     need the client secret.
4. Add to `.env`:
   ```
   GOOGLE_CLIENT_ID=your-id.apps.googleusercontent.com
   GOOGLE_ALLOWED_EMAILS=you@example.com,another@example.com
   ```
   Setting `GOOGLE_ALLOWED_EMAILS` is recommended. Otherwise anyone who passes the site password can
   create an account through Google while registration is open.
5. Restart the server. The sign-in screen now shows the Google button.

## How it works

- **Existing account:** sign in with your password, then Profile > Sign-in and security > Google >
  Link. From then on the Google button is enough.
- **New account:** with `REGISTRATION=open` the account is created at the first Google sign-in
  (user name = e-mail). With `REGISTRATION=closed` Google creates no new accounts; only linked
  accounts can sign in.
- **Forgot your password:** sign in with Google, then Profile > Password > Change (or Set) and
  confirm again with Google. Without Google use `python reset_password.py username new-password`
  on the computer that runs the server. There is no e-mail reset because the server sends no e-mail.
- Signing in with Google does not ask for Sousto's own 2FA code. Password sign-in still does.
- You can unlink Google only on an account that has a password set.

## If the button does not appear

- Check that `GOOGLE_CLIENT_ID` is in `.env` and that the server was restarted (`/api/version` must
  contain `"google"`).
- The origin in the Google console must match the browser address exactly (https, no trailing
  slash). Changes in the console can take a few minutes.
- Turn off ad blockers for the page; they block `accounts.google.com`.
- "Access blocked" means your e-mail is not in the **Test users** list.
