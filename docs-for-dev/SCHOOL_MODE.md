# School mode

School mode turns the tutor into a K-12 school deployment: students, teachers
and parents sign in with Google, each student has a board, grade and language,
and student chats run under guardrails. It is off unless
`data/system/school.json` exists with `"enabled": true`.

## 1. Create the Google OAuth client

First run the setup check. It prints the exact redirect URI, scopes and API
links for this install's ports, and lists what is still missing:

```bash
python scripts/check_google_sign_in.py
```

Then, in [Google Cloud Console](https://console.cloud.google.com/), signed in
with the school's Google account:

1. **Project**: create one (for example "School Tutor") or pick an existing one.
2. **Google Auth Platform → Branding**: app name, support email, logo
   (optional) and developer contact email.
3. **Audience**:
   - *Internal* if the school uses Google Workspace (for Education) and only
     school accounts should sign in. Google then blocks every other account,
     including parents' Gmail.
   - *External* otherwise. While the app is in *Testing*, only the test users
     you add here (up to 100) can sign in, and Google expires their refresh
     tokens after 7 days. Press *Publish app* for everyone; Classroom,
     Calendar and Tasks are "sensitive" scopes and need Google's verification
     before unverified-app warnings go away. Gmail is "restricted" and also
     needs a security review.
4. **Data access → Add or remove scopes**: add the scopes the setup check lists.
5. **APIs & Services → Library**: enable each API the setup check lists
   (Classroom, Calendar, Tasks, and so on).
6. **Clients → Create client** → *Web application*. Under *Authorized redirect
   URIs* add the URI from the setup check, character for character (on an
   install whose backend runs on port 8011 that is
   `http://127.0.0.1:8011/api/auth/google/callback`). Use `127.0.0.1`, not
   `localhost`, unless `redirect_uri` says `localhost`. No JavaScript origin is
   needed: the backend does the sign-in.
7. Copy the client ID and secret into `school.json` (`google.client_id`,
   `google.client_secret`), or pass them at launch as `GOOGLE_OAUTH_CLIENT_ID`
   and `GOOGLE_OAUTH_CLIENT_SECRET`. Google shows the secret only when the
   client is created, so download the JSON then.
8. Run the setup check again. It tests the ID and secret with Google without
   signing anyone in. Restart the backend when it says "Ready".

`redirect_uri` and `frontend_url` default to `127.0.0.1` on the backend and
web ports this install runs on (`BACKEND_PORT` / `FRONTEND_PORT` or
`data/user/settings/system.json`). Set them in `school.json` for a real domain;
Google needs `https` for anything except `127.0.0.1` and `localhost`.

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

## 9. Student defaults

`student_defaults` in `school.json` sets what every student gets. Students cannot
change these, and a change reaches every student on their next request:

| Key | Default | Effect |
| --- | --- | --- |
| `quizzes` | `true` | Practice quizzes (the `deep_question` mode), including "quiz me" in chat |
| `web_search` | `true` | Web search for school research; the policy limits it to learning and asks for educational sources |
| `daily_minutes` | `60` | Tutor time per day (sittings of activity); `0` turns it off |
| `daily_questions` | `100` | Questions per day; `0` turns it off |
| `homework_help` | `"graded"` | Hints for easy work, a worked method for medium, the full solution or full researched answer for hard work or after two hints. `"hints_only"` never gives the final answer |
| `auto_read_aloud_max_grade` | `6` | Replies are read aloud automatically up to this grade |
| `leaderboard` | `true` | Class leaderboard for students |
| `clear_chats_each_year` | `true` | At the new academic year, last year's chats are summarised and cleared |
| `academic_year_start` | `"04-01"` | Month-day the academic year starts |
| `timezone` | `"Asia/Kolkata"` | When the school day (and year) starts |

Replies use UK English (British spelling) unless the student's profile language is
another language. The interface language is English for every school account. A
school deployment always requires sign-in, whatever `auth.json` says.

Daily limits count the student's own messages since midnight in the school's
time zone; `GET /api/school/me/settings` returns the defaults and what is left
today. When a limit is reached the next message is declined kindly.

**Pass-on summary.** The first time a student uses the tutor in a new academic
year, a summary of the year that ended (learning time, questions, subjects and
mastery, quiz accuracy, focus, topics studied) is saved to
`data/system/school/passon/<user id>/<year>.json` and given to the tutor as
context. Then, with `clear_chats_each_year`, conversations last active before
the new year are deleted. Learning paths and mastery are kept.

## 10. Today page, rewards, leaderboard and teacher dashboard

- **Students** land on `/today` after Google sign-in. It shows today's classes, homework due, the next test with its readiness, "pick up where you left off", today's limits, the performance strip (streak, minutes, practice accuracy, homework, test readiness, mastery), coins and badges, and the class leaderboard (`/today/leaderboard`).
- **Points (coins)**: 1 for each question, 2 for each practice answer, 3 more for each correct answer, 5 for each active day, and 10 for each knowledge point mastered. Points are computed from stored data on request, so there is no ledger. The weekly leaderboard ranks this week's points, which reset each Monday in the school time zone, and so rewards effort rather than marks. Sundays never break a streak.
- **Classes**: a student's class is their grade plus `section` from `student_profiles` (for example `7-A`). `student_profiles.<email>.name` sets the first name shown; otherwise it is taken from the email. The leaderboard shows first names only: the top 10 plus the student's own rank.
- **Teachers** land on `/my-classes`. It has a table for each class (minutes, active days, questions, practice accuracy, mastery, weakest subject, homework, focus) and a "needs attention" list for: no activity, often off-topic, low accuracy, homework behind, a test soon without being ready, or a wellbeing concern raised. `teacher_classes` in `school.json` (`{"teacher@school": ["7-A"]}`) limits a teacher to certain classes; a teacher without an entry sees all classes. A teacher or the admin can switch the leaderboard off for a class (stored in `data/system/school/class_settings.json`).

Endpoints: `GET /api/school/me/home`, `GET /api/school/me/leaderboard`,
`GET /api/school/teacher/classes`, `GET /api/school/teacher/classes/{class}`,
`PUT /api/school/teacher/classes/{class}/leaderboard`.

## 11. Class curriculum designed by teachers

Teachers open **Class curriculum** (`/my-classes/curriculum`) and pick a class and subject. They can choose **Draft with AI**, giving the board, the number of chapters and lessons, the first lesson date, lessons per week and optional notes. The AI drafts the chapters in teaching order. Each lesson gets objectives, notes, and easy, medium and hard practice questions, and each chapter gets a 5-question test. Lessons are dated on school days from the first date (Sundays are skipped). The draft is saved unpublished. The teacher then edits titles, dates, notes and questions, and chooses **Save and publish**. Teachers can also **Start empty**.

Students open **My subjects** (`/subjects`). A lesson unlocks on its date in the school time zone. A student reads the notes, answers the practice questions (the first answer counts, and the answer key is only shown afterwards), and marks the lesson done. A chapter's test unlocks once every lesson in it is done. Curriculum answers earn points like any practice. The tutor is told which unlocked lessons the student hasn't finished, so it can link its help to them.

Storage: `data/system/school/curriculum/<class>__<subject>.json` and
`data/system/school/curriculum_progress/<user id>.json`.

Code: `deeptutor/multi_user/` (`school_config.py`, `google_identity.py`,
`school_guardrails.py`, `dmit_profile.py`, `school_day.py`, `school_voice.py`,
`school_dashboard.py`, `school_student.py`, `school_limits.py`,
`school_year.py`, `school_progress.py`, `school_curriculum.py`) and `deeptutor/api/routers/` (`google_auth.py`, `school.py`).

## 12. Ask my teacher (doubt queue)

When the tutor's help is not enough, a student can raise a doubt for their
subject teacher from **Ask my teacher** (`/ask-teacher`). The tutor also
suggests it when a student stays stuck.

* Each doubt has a subject, the question and (optionally) what the student has
  tried. It is stored as one file under `data/system/school/doubts/`.
* Status: `waiting` (for the teacher) → `replied` → `resolved`. A student reply
  puts it back to `waiting`. A student can have at most 20 open doubts.
* Teachers see doubts from their classes (`teacher_classes`) at
  **Student doubts** (`/my-classes/doubts`), filter by status, answer, and close.
  The name students see comes from `staff_names` (email → display name), else
  "Teacher".
* The student's Today page shows how many doubts are waiting or answered.

API: `GET|POST /api/school/me/doubts`, `POST /api/school/me/doubts/{id}/reply|resolve`,
`GET /api/school/teacher/doubts?status=`, `POST /api/school/teacher/doubts/{id}/reply|resolve`.

## 13. Several schools in one install, and demo data

One install can serve several schools. In `school.json`:

```json
"schools": {"greenfield": {"name": "Greenfield Public School", "board": "CBSE"}},
"student_profiles": {"pupil@...": {"school": "greenfield", "grade_level": "7", "section": "A"}},
"staff_schools": {"teacher@...": "greenfield"},
"teacher_classes": {"teacher@...": ["7-A", "7-B"]}
```

* A student's class key becomes `<school>:<grade>-<section>` (for example
  `greenfield:7-A`), so class dashboards, leaderboards, curricula and doubts
  never mix two schools' "7-A". Students without a school keep the plain key.
* A teacher sees only their school's classes (`staff_schools`); `teacher_classes`
  may list plain classes ("7-A") within that school. When `schools` is set, a
  teacher without a school sees no classes. The admin sees every school.
* The tutor introduces itself with the student's school name, and uses the
  school's board when the student's profile names none.

**Demo data.** `python scripts/seed_school_demo.py` (after the admin account
exists) adds two CBSE schools (Greenfield Public School, Sunrise Vidyalaya;
grades 4, 7, 10) and two IB schools (Lakeside International School, Horizon
World School; grades 5, 8, 11), sections A and B, two students per class, three
teachers and one parent per school. Students get a week of chat activity, a
published Science chapter for the grade 7/8 A class with practice answers, and
two "Ask my teacher" doubts per school. All demo emails end in `.example`.
One generated password and the account list are written to
`data/system/school/demo_accounts.txt`. Running it again keeps existing accounts
and adds the activity only once.

## 14. ULL Auremont pilot and the CBSE syllabus (Nursery to Class 10)

The app ships the CBSE syllabus for Nursery, LKG, UKG and Classes 1-10 in
`deeptutor/multi_user/syllabus/cbse/`, one Markdown file per grade, following
the current NCERT books (including the new 2025-27 books: Mridang, Sarangi,
Santoor, Veena, Maths Mela, Our Wondrous World, Poorvi, Malhar, Ganita
Prakash, Curiosity, Exploring Society, and for Class 9 Kaveri, Ganga, Ganita
Manjari, Exploration and Understanding Society). Pre-primary grades follow
NCF-FS play-based themes. Each file lists subjects (`## Subject | Book`),
chapters (`- Chapter | topic; topic`) and topics; a topic becomes a lesson.
Language chapters (stories and poems) get four standard lessons. Edit the file
to change the syllabus; nothing else needs to change.

Set up the pilot school (the CBSE school of the ULL India group) from the
project root, after the admin account exists:

```bash
python scripts/setup_pilot_school.py                  # school + every class + every curriculum
python scripts/setup_pilot_school.py --sections A,B   # two sections per grade
python scripts/setup_pilot_school.py --fill           # then AI-write every lesson, in a loop
```

Setup adds `ull-auremont` to `schools` with its `classes`, keeps every other
setting, and creates a **published** curriculum for every subject of every
class, with lessons dated across the school year from `academic_year_start`.
Curricula that already exist are kept unless `--replace` is given.

`--fill` loops over every chapter of every class and asks the AI model set in
Settings for each lesson's objectives, notes and three practice questions, and
the chapter summary and 5-question test. It saves after each chapter, caches
the content per grade, subject and chapter in
`data/system/school/syllabus_fill/` (so other sections reuse it without a new
call), and skips finished chapters, so it can be stopped and run again.
`--limit N` caps the number of AI calls in one run.

Admins and teachers can also read the syllabus over the API, and an admin can
set up any school's classes from it:

| Endpoint | Meaning |
| --- | --- |
| `GET /api/school/admin/syllabus?board=CBSE` | Grades, subjects, books, chapter and lesson counts. |
| `GET /api/school/admin/syllabus/{grade}/{subject}` | One subject's chapters and lessons. |
| `POST /api/school/admin/schools/{school}/syllabus` | Create curricula for `grades` and `sections` (admin). |

A teacher's AI draft (`/teacher/curriculum/.../draft`) now uses the syllabus
chapter list for the board, grade and subject when there is one.
