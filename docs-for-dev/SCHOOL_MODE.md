# School mode

School mode turns the tutor into a K-12 school deployment: students, teachers
and parents sign in with Google, each student has a board, grade and language,
and student chats run under guardrails. It is off unless
`data/system/school.json` exists with `"enabled": true`.

## 1. Create the Google OAuth client

1. In Google Cloud Console, create an **OAuth client ID** of type *Web application*.
2. Add the authorized redirect URI `http://127.0.0.1:8001/api/auth/google/callback`.
3. Enable the APIs for the Workspace apps you list in `workspace_scopes`
   (Classroom, Calendar, Tasks, Sheets, Gmail, Meet).
4. Put the client ID and secret in `school.json`, or pass them at launch as
   `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET`.

Auth must be enabled (`data/user/settings/auth.json` → `"enabled": true`), and the
school admin account must already exist: Google sign-in never creates the first
admin.

## 2. `data/system/school.json`

```json
{
  "enabled": true,
  "school_name": "Example Public School",
  "tutor_name": "School Tutor",
  "default_language": "English",
  "google": {
    "client_id": "....apps.googleusercontent.com",
    "client_secret": "...",
    "redirect_uri": "http://127.0.0.1:8001/api/auth/google/callback",
    "frontend_url": "http://127.0.0.1:3782/",
    "student_domains": ["students.example.edu.in"],
    "teacher_domains": ["example.edu.in"],
    "allow_parent_accounts": true,
    "role_overrides": {"principal@example.edu.in": "teacher"},
    "parent_links": {"parent@gmail.com": ["child@students.example.edu.in"]},
    "workspace_scopes": ["classroom", "calendar", "tasks"]
  },
  "student_profiles": {
    "child@students.example.edu.in": {"grade_level": "7", "curriculum": "CBSE", "language": "Hindi"}
  },
  "guardrails": {"enabled": true, "extra_blocked_terms": []}
}
```

| Setting | Meaning |
| --- | --- |
| `student_domains` / `teacher_domains` | Email domains that become student or teacher accounts on first sign-in. |
| `allow_parent_accounts` | Any other verified Google account becomes a parent account. Set `false` to allow only school domains. |
| `role_overrides` | Per-email role (`student`, `teacher`, `parent`). Admin is never granted through Google. |
| `parent_links` | Parent email → children's emails. Linked with the "view reports" permission when both have signed in. |
| `student_profiles` | Board (`curriculum`), `grade_level` and `language` per student, re-applied at every sign-in. Students without a language get `default_language`. |
| `workspace_scopes` | Read-only Google apps to request: `classroom`, `calendar`, `meet`, `gmail`, `sheets`, `tasks`. The refresh token is stored encrypted in `data/system/google_tokens/`. Gmail and Meet scopes need Google's app verification before public use. |

## 3. Guardrails

For student accounts the tutor gets a standing policy (stay on learning, redirect
distractions kindly, refuse unsafe requests, care response with the Tele MANAS
helpline for self-harm, no personal details, grade-appropriate hints, reply
language) plus a per-turn notice when a message looks off-topic, unsafe or
concerning. Every account in school mode is told to present itself as the
school's tutor and never name the AI company or model behind it.

Each student message's category (never its text) is appended to
`data/system/school/focus/<user id>.jsonl`; `focus_summary()` turns that into
the focus score for the parent dashboard.

Code: `deeptutor/multi_user/school_config.py`, `google_identity.py`,
`school_guardrails.py`, and `deeptutor/api/routers/google_auth.py`.
