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
  getJson<{ classes: ClassSummary[] }>("/api/school/teacher/classes");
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
