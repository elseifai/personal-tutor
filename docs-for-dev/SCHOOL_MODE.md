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
    "default_role": "student",
    "role_overrides": {"principal@example.edu.in": "teacher"},
    "parent_links": {"parent@gmail.com": ["child@students.example.edu.in"]},
    "workspace_scopes": ["classroom", "calendar", "tasks"]
  },
  "student_profiles": {
    "child@students.example.edu.in": {"grade_level": "7", "curriculum": "CBSE", "language": "Hindi"}
  },
  "dmit": {"endpoint": "https://assessments.example.com/dmit/lookup", "api_key": "..."},
  "school_mcp": {"url": "http://127.0.0.1:8765/mcp", "headers": {}},
  "guardrails": {"enabled": true, "extra_blocked_terms": []}
}
```

| Setting | Meaning |
| --- | --- |
| `student_domains` / `teacher_domains` | Email domains that become student or teacher accounts on first sign-in. |
| `default_role` | Role for any other verified Google account: `student` (default, so every student email can sign in), `parent`, or `none` to allow only listed domains and people. Parents listed in `parent_links` always get the parent role. |
| `role_overrides` | Per-email role (`student`, `teacher`, `parent`). Admin is never granted through Google. |
| `parent_links` | Parent email → children's emails. Linked with the "view reports" permission when both have signed in. |
| `student_profiles` | Board (`curriculum`), `grade_level` and `language` per student, re-applied at every sign-in. Students without a language get `default_language`. |
| `workspace_scopes` | Read-only Google apps to request: `classroom`, `calendar`, `meet`, `gmail`, `sheets`, `tasks`. The refresh token is stored encrypted in `data/system/google_tokens/`. Gmail and Meet scopes need Google's app verification before public use. |

| `dmit` | Where to fetch each student's DMIT report once, at first sign-in: `POST {"email": ...}` with the API key as a Bearer token, returning the report JSON. `DMIT_API_KEY` overrides the key. |
| `school_mcp` | The school's MCP server (streamable HTTP). `SCHOOL_MCP_URL` and `SCHOOL_MCP_TOKEN` override it. |

## 3. DMIT learning profile

The report JSON (shape in `deeptutor/multi_user/dmit_profile.py`) is reduced to
learning-style mix, brain dominance, personality and character types, the eight
multiple-intelligence grades, strengths and areas to strengthen. Contact
details, birthdays and raw fingerprint values are dropped. The result is kept
in `data/system/school/dmit/<user id>.json` and turned into teaching guidance
that the tutor follows without ever mentioning the assessment.

Admins can upload or replace a report: `PUT /api/school/students/{user_id}/dmit`
with the JSON body. Admins and teachers can read it with `GET` on the same path.

## 4. School day (timetable, homework, tests)

The backend calls the school's MCP server with the student's identity (the
model never calls it, so a student only sees their own data). Tools, each
taking `email` and returning JSON:

| Tool | Returns |
| --- | --- |
| `get_timetable` | Today's periods: time, subject, teacher, topic taught |
| `get_homework` | Homework with subject, task, due date and status (`pending`, `submitted`, ...) |
| `get_upcoming_tests` | Tests with subject, name, date and syllabus list |
| `get_week_plan` | What each subject covers this week and next |

Until the school's server is ready, run the mock that implements the same
contract with sample data: `python scripts/mock_school_mcp.py` (port 8765).

Google Classroom work due this week and today's Calendar events are added from
the student's Google sign-in. The combined summary is cached for 10 minutes and
shown to the tutor on every student turn, so it can plan revision, guide
homework and prepare for tests.

## 5. Voice and video in the student's language

With the free Edge speech provider selected in Settings → Text-to-Speech,
read-aloud, voice chat and video lesson narration use an Indian voice for the
student's language (English, Hindi, Marathi, Gujarati, Tamil, Telugu, Kannada,
Malayalam, Bengali, Urdu). Speech-to-text gets the matching language hint with
any provider. Students can use chat, guided learning paths, reading, video
lessons and visual explanations; their age band follows their grade.

## 6. Parent dashboard

`/progress` shows each linked child (parents land there after Google sign-in);
students see their own. `GET /api/school/dashboard?days=7|30` returns:

- Home: learning minutes per day, active days and streak, mastery per learning
  path, quiz accuracy vs the previous period, focus score.
- School: homework done vs set, Classroom work due, and readiness for each
  upcoming test (mastery of learning paths matching its subject or syllabus).

## 7. School-managed accounts

In school mode only the admin configures the app. Every other account
(student, parent, teacher, or a password account an admin created) runs under
the school's default learning policy: no model, provider, service, tool, MCP or
plugin settings, and no self-editing of the learning profile. The web app shows
non-admins only the General and Appearance settings, and "Models & services"
is admin-only in every mode.

## 8. Guardrails

For student accounts the tutor gets a standing policy (stay on learning, redirect
distractions kindly, refuse unsafe requests, care response with the Tele MANAS
helpline for self-harm, no personal details, grade-appropriate hints, reply
language) plus a per-turn notice when a message looks off-topic, unsafe or
concerning. Every account in school mode is told to present itself as the
school's tutor and never name the AI company or model behind it.

Each student message's category (never its text) is appended to
`data/system/school/focus/<user id>.jsonl`; `focus_summary()` turns that into
the focus score for the parent dashboard.

Code: `deeptutor/multi_user/` (`school_config.py`, `google_identity.py`,
`school_guardrails.py`, `dmit_profile.py`, `school_day.py`, `school_voice.py`,
`school_dashboard.py`) and `deeptutor/api/routers/` (`google_auth.py`, `school.py`).
