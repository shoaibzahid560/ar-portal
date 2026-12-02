# HIPAA mode

The portal runs as an internal tool with **HIPAA mode off**. Everything HIPAA-specific sits behind one
setting, `HIPAA_MODE`, so it can be switched on later without code changes. Every place it changes is marked
with a `HIPAA:` comment in the code (search the project for `HIPAA:`).

## What HIPAA mode changes

| Area | HIPAA mode off (today) | HIPAA mode on | Where |
| --- | --- | --- | --- |
| Automatic sign-out | 8 hours idle, 24 hours in total | 30 minutes idle, 12 hours in total | `app/core/config.py` (`session_idle`, `session_lifetime`), `app/modules/auth/service.py` |
| Notice on report files with patient details | "Confidential: contains patient details. For internal use by the AR team only." | "Contains patient information (PHI). Store and share it only as your HIPAA policy allows." | `app/modules/reports/render.py` (`phi_notice`) |
| Google sign-in on `APP_ENV=production` (when `GOOGLE_SIGN_IN=true`) | Any registered Google account (`ALLOWED_GOOGLE_DOMAIN=*`) allowed | Company Google Workspace domain required | `app/core/config.py` (`require_company_domain_outside_local`) |

## Already in place in both modes

These are good practice for any internal tool and stay on regardless:

- Sign-in only for registered, active people; roles and per-practice access checked on the server.
- Passwords stored only as scrypt hashes; temporary passwords must be changed at first sign-in; five wrong
  passwords lock the account for 15 minutes.
- Append-only audit log: sign-ins, refused actions, uploads, claim changes, exports and downloads.
- Report files logged with who, what, filters and scope; only the requester can download, and files expire.
- No patient details in logs, error reports or notifications.
- Two-person approval for imports; client accounts see no patient names unless switched on per client.

## Before switching HIPAA mode on

Switching the setting is the easy part. Real patient data also needs these, outside the code:

1. **Signed Business Associate Agreements (BAAs)** with every service that stores or carries the data:
   - hosting for the API and web app: Vercel Pro with the HIPAA add-on, or Google Cloud (Cloud Run) with
     Google Cloud's BAA;
   - the database and files: Supabase Team plan with the HIPAA add-on, or Google Cloud SQL and Cloud
     Storage under the same Google Cloud BAA;
   - Google Workspace (sign-in), with its BAA accepted in the Admin console.
2. **A second sign-in factor.** Email and password alone is one factor. Either switch Google sign-in back
   on (`GOOGLE_SIGN_IN=true`) with a company Google Workspace domain that enforces 2-step verification, or
   add a second factor (such as an authenticator app) to password sign-in. Marked `HIPAA:` in
   `app/core/config.py`.
3. **Backups and retention:** automatic database backups, and agreed retention for uploads, report files
   and the audit log.
4. **Access reviews:** a regular check of who has which role, grant and practice.
5. **Compliance sign-off** from the company's compliance owner.

## How to switch it on

1. Complete the checklist above.
2. In the API's settings (Vercel, Google Cloud or `.env`), set:

   ```
   HIPAA_MODE=true
   APP_ENV=production
   GOOGLE_SIGN_IN=true
   ALLOWED_GOOGLE_DOMAIN=<company Workspace domain>
   ```

3. Redeploy the API. People are signed out after 30 minutes without activity from then on.
