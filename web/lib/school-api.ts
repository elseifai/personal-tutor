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
