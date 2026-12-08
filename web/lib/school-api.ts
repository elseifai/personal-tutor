import { apiFetch, apiUrl } from "@/lib/api";

export interface SubjectMastery {
  name: string;
  mastery_percent: number;
  mastered_points: number;
  total_points: number;
}

export interface TestReadiness {
  subject: string;
  name: string;
  date: string;
  days_left: number | null;
  readiness_percent: number | null;
  practised: boolean;
}

export interface StudentKpis {
  student: { id: string; username: string };
  days: number;
  home: {
    learning_minutes: number;
    daily_minutes: Record<string, number>;
    active_days: number;
    streak_days: number;
    subjects: SubjectMastery[];
    average_mastery_percent: number | null;
    quiz: {
      answered: number;
      accuracy_percent: number | null;
      previous_accuracy_percent: number | null;
      change: number | null;
    };
    focus: { total: number; focus_score: number | null };
  };
  school: {
    connected: boolean;
    homework: {
      assigned: number;
      done: number;
      completion_percent: number | null;
      pending: Array<{ subject: string; task: string; due: string }>;
      classroom_due_this_week: number;
    };
    tests: TestReadiness[];
    timetable_today: Array<{ time?: string; subject?: string; topic?: string }>;
  };
}

export interface SchoolDashboard {
  view: string;
  students: StudentKpis[];
}

export async function fetchSchoolDashboard(days: 7 | 30): Promise<SchoolDashboard> {
  const res = await apiFetch(apiUrl(`/api/school/dashboard?days=${days}`));
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as SchoolDashboard;
}

async function getJson<T>(path: string): Promise<T> {
  const res = await apiFetch(apiUrl(path));
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as T;
}

export interface UsageToday {
  minutes_used: number;
  minutes_limit: number;
  minutes_left: number | null;
  questions_used: number;
  questions_limit: number;
  questions_left: number | null;
  resets_at: string;
}

export interface LeaderboardEntry {
  rank: number;
  name: string;
  points: number;
  is_me?: boolean;
}

export interface Leaderboard {
  enabled: boolean;
  class: string;
  class_size?: number;
  resets_at?: string;
  entries: LeaderboardEntry[];
  me: LeaderboardEntry | null;
}

export interface Badge {
  id: string;
  name: string;
}

export interface StudentHome {
  name: string;
  date: string;
  class: string;
  usage_today: UsageToday;
  today: {
    timetable: Array<{ time?: string; subject?: string; topic?: string; period?: string }>;
    homework_pending: Array<{ subject: string; task: string; due: string }>;
    next_test: TestReadiness | null;
    school_connected: boolean;
  };
  continue: {
    learning_path: { name: string; mastery_percent: number } | null;
    chat: { id: string; title: string } | null;
  };
  stats: {
    streak_days: number;
    minutes_today: number;
    practice_accuracy_percent: number | null;
    practice_answered: number;
    homework_percent: number | null;
    test_readiness_percent: number | null;
    average_mastery_percent: number | null;
  };
  rewards: {
    coins: number;
    points_this_week: number;
    streak_days: number;
    badges: Badge[];
  };
  leaderboard: Leaderboard;
  doubts?: { waiting: number; replied: number };
}

export interface ClassSummary {
  class: string;
  students: number;
  leaderboard_enabled: boolean;
}

export interface ClassStudentRow {
  id: string;
  email: string;
  name: string;
  learning_minutes: number;
  active_days: number;
  streak_days: number;
  questions: number;
  quiz_accuracy_percent: number | null;
  practice_answered: number;
  average_mastery_percent: number | null;
  weakest_subject: string | null;
  homework_percent: number | null;
  focus_percent: number | null;
  self_harm_flags: number;
  points_this_week: number;
  needs_attention: string[];
}

export interface ClassView {
  class: string;
  days: number;
  students: ClassStudentRow[];
  leaderboard_enabled: boolean;
  averages: Record<
    | "learning_minutes"
    | "quiz_accuracy_percent"
    | "average_mastery_percent"
    | "homework_percent"
    | "focus_percent",
    number | null
  >;
  active_students: number;
  needs_attention: number;
}

export const fetchStudentHome = () => getJson<StudentHome>("/api/school/me/home");
export const fetchLeaderboard = () => getJson<Leaderboard>("/api/school/me/leaderboard");
export const fetchClasses = () =>
  getJson<{ classes: ClassSummary[]; schools?: SchoolNames }>("/api/school/teacher/classes");
export const fetchClassView = (classId: string, days: 7 | 30) =>
  getJson<ClassView>(
    `/api/school/teacher/classes/${encodeURIComponent(classId)}?days=${days}`,
  );

export async function setClassLeaderboard(classId: string, enabled: boolean): Promise<void> {
  const res = await apiFetch(
    apiUrl(`/api/school/teacher/classes/${encodeURIComponent(classId)}/leaderboard`),
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled }),
    },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
}

// ------------------------------------------------------------- curriculum

async function sendJson<T>(path: string, method: string, body?: unknown): Promise<T> {
  const res = await apiFetch(apiUrl(path), {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = (await res.json()) as { detail?: unknown };
      if (typeof data.detail === "string") detail = data.detail;
    } catch {
      /* not JSON */
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export type QuestionLevel = "easy" | "medium" | "hard";

export interface CurriculumQuestion {
  id?: string;
  level: QuestionLevel;
  question: string;
  options: string[];
  answer_index: number;
  explanation: string;
}

export interface CurriculumLesson {
  id?: string;
  title: string;
  date: string;
  objectives: string[];
  notes: string;
  practice: CurriculumQuestion[];
}

export interface CurriculumChapter {
  id?: string;
  title: string;
  summary: string;
  lessons: CurriculumLesson[];
  test: CurriculumQuestion[];
}

export interface Curriculum {
  class: string;
  subject: string;
  board: string;
  grade: string;
  status: "draft" | "published";
  chapters: CurriculumChapter[];
  updated_at?: number | null;
  updated_by?: string;
}

export interface CurriculumSummary {
  class: string;
  subject: string;
  board: string;
  status: "draft" | "published";
  chapters: number;
  lessons: number;
  updated_at?: number | null;
}

export interface DraftRequest {
  board: string;
  grade?: string;
  chapters: number;
  lessons_per_chapter: number;
  lessons_per_week: number;
  start_date: string;
  notes: string;
}

const curriculumPath = (classId: string, subject: string) =>
  `/api/school/teacher/curriculum/${encodeURIComponent(classId)}/${encodeURIComponent(subject)}`;

export const fetchCurriculumList = () =>
  getJson<{ classes: string[]; curricula: CurriculumSummary[]; schools?: SchoolNames }>(
    "/api/school/teacher/curriculum",
  );
export const fetchCurriculum = (classId: string, subject: string) =>
  getJson<Curriculum>(curriculumPath(classId, subject));
export const saveCurriculum = (curriculum: Curriculum) =>
  sendJson<Curriculum>(curriculumPath(curriculum.class, curriculum.subject), "PUT", curriculum);
export const draftCurriculum = (classId: string, subject: string, request: DraftRequest) =>
  sendJson<Curriculum>(`${curriculumPath(classId, subject)}/draft`, "POST", request);
export const publishCurriculum = (classId: string, subject: string, published: boolean) =>
  sendJson<Curriculum>(`${curriculumPath(classId, subject)}/publish`, "POST", { published });

export interface StudentLessonSummary {
  id: string;
  title: string;
  date: string;
  unlocked: boolean;
  done: boolean;
  practice_total: number;
  practice_answered: number;
}

export interface StudentChapter {
  id: string;
  title: string;
  summary: string;
  lessons: StudentLessonSummary[];
  progress_percent: number;
  test: { questions: number; unlocked: boolean; answered: number; score_percent: number | null };
}

export interface StudentSubject {
  subject: string;
  board: string;
  chapters: StudentChapter[];
  progress_percent: number;
}

export interface StudentQuestion {
  id: string;
  level: QuestionLevel;
  question: string;
  options: string[];
  answered: boolean;
  chosen?: number;
  correct?: boolean;
  answer_index?: number;
  explanation?: string;
}

export interface StudentLesson {
  subject: string;
  chapter: { id: string; title: string };
  id: string;
  title: string;
  date: string;
  objectives: string[];
  notes: string;
  done: boolean;
  practice: StudentQuestion[];
}

export interface StudentTest {
  subject: string;
  chapter: { id: string; title: string };
  questions: StudentQuestion[];
}

export const fetchMyCurriculum = () =>
  getJson<{ class: string; subjects: StudentSubject[] }>("/api/school/me/curriculum");
export const fetchMyLesson = (lessonId: string) =>
  getJson<StudentLesson>(`/api/school/me/curriculum/lessons/${encodeURIComponent(lessonId)}`);
export const fetchMyTest = (chapterId: string) =>
  getJson<StudentTest>(`/api/school/me/curriculum/tests/${encodeURIComponent(chapterId)}`);
export const markLessonDone = (lessonId: string) =>
  sendJson<{ done: boolean }>(
    `/api/school/me/curriculum/lessons/${encodeURIComponent(lessonId)}/done`,
    "POST",
  );
export const answerQuestion = (questionId: string, choice: number) =>
  sendJson<StudentQuestion>(
    `/api/school/me/curriculum/questions/${encodeURIComponent(questionId)}/answer`,
    "POST",
    { choice },
  );

// --------------------------------------------------------- ask my teacher

export type DoubtStatus = "waiting" | "replied" | "resolved";

export interface Doubt {
  id: string;
  student_name: string;
  student_email?: string;
  class: string;
  subject: string;
  question: string;
  tried: string;
  status: DoubtStatus;
  created_at: number;
  updated_at: number;
  messages: Array<{ author: "teacher" | "student"; name: string; text: string; at: number }>;
}

export const fetchMyDoubts = () => getJson<{ doubts: Doubt[] }>("/api/school/me/doubts");
export const askTeacher = (subject: string, question: string, tried: string) =>
  sendJson<Doubt>("/api/school/me/doubts", "POST", { subject, question, tried });
export const replyToTeacher = (id: string, text: string) =>
  sendJson<Doubt>(`/api/school/me/doubts/${encodeURIComponent(id)}/reply`, "POST", { text });
export const resolveMyDoubt = (id: string) =>
  sendJson<Doubt>(`/api/school/me/doubts/${encodeURIComponent(id)}/resolve`, "POST");
export const fetchTeacherDoubts = (status: DoubtStatus | "") =>
  getJson<{ doubts: Doubt[]; counts: Record<DoubtStatus, number>; schools?: SchoolNames }>(
    `/api/school/teacher/doubts${status ? `?status=${status}` : ""}`,
  );
export const answerDoubt = (id: string, text: string) =>
  sendJson<Doubt>(`/api/school/teacher/doubts/${encodeURIComponent(id)}/reply`, "POST", { text });
export const closeDoubt = (id: string) =>
  sendJson<Doubt>(`/api/school/teacher/doubts/${encodeURIComponent(id)}/resolve`, "POST");

// ----------------------------------------------------------- multi-school

/** School id -> display name, sent with teacher lists. */
export type SchoolNames = Record<string, string>;

/**
 * A class key is "7-A", or "dps-north:7-A" when one install serves several
 * schools. Show the school name only when the viewer may see several schools.
 */
export function classLabel(key: string, schools?: SchoolNames): string {
  const at = key.indexOf(":");
  if (at < 0) return key;
  const local = key.slice(at + 1);
  const school = schools?.[key.slice(0, at)];
  return school && Object.keys(schools ?? {}).length > 1 ? `${school} · ${local}` : local;
}
