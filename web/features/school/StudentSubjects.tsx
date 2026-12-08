"use client";

import Link from "next/link";
import { Check, Lock } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import {
  fetchMyCurriculum,
  fetchMyLesson,
  fetchMyTest,
  markLessonDone,
  type StudentLesson,
  type StudentSubject,
  type StudentTest,
} from "@/lib/school-api";

import QuestionCard from "./QuestionCard";
import { Bar, Card, Empty } from "./ui";

type View = { kind: "list" } | { kind: "lesson"; id: string } | { kind: "test"; id: string };

function LessonView({ id, onBack }: { id: string; onBack: () => void }) {
  const { t } = useTranslation();
  const [lesson, setLesson] = useState<StudentLesson | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    fetchMyLesson(id)
      .then((result) => live && setLesson(result))
      .catch((exc: Error) => live && setError(exc.message));
    return () => {
      live = false;
    };
  }, [id]);

  const finish = async () => {
    if (!lesson) return;
    try {
      await markLessonDone(lesson.id);
      setLesson({ ...lesson, done: true });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : t("Something went wrong."));
    }
  };

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <button type="button" onClick={onBack} className="text-sm text-[var(--primary)] hover:underline">
        ← {t("All subjects")}
      </button>
      {error && <p className="text-sm text-red-500">{error}</p>}
      {!lesson && !error && <div aria-busy="true">{t("Loading...")}</div>}
      {lesson && (
        <>
          <div>
            <p className="text-xs text-[var(--muted-foreground)]">
              {lesson.subject} · {lesson.chapter.title}
            </p>
            <h1 className="text-[24px] font-semibold tracking-tight">{lesson.title}</h1>
          </div>
          {lesson.objectives.length > 0 && (
            <Card title={t("You will learn")}>
              <ul className="list-disc space-y-1 pl-5 text-sm">
                {lesson.objectives.map((objective) => (
                  <li key={objective}>{objective}</li>
                ))}
              </ul>
            </Card>
          )}
          {lesson.notes && (
            <Card title={t("Notes")}>
              <MarkdownRenderer content={lesson.notes} variant="prose" />
            </Card>
          )}
          {lesson.practice.length > 0 && (
            <Card title={t("Practice")}>
              <div className="space-y-3">
                {lesson.practice.map((question, index) => (
                  <QuestionCard key={question.id} question={question} index={index} />
                ))}
              </div>
            </Card>
          )}
          <div className="flex flex-wrap gap-2">
            <Link
              href="/chat"
              className="rounded-lg border border-[var(--border)] px-4 py-2 text-sm hover:bg-[var(--muted)]"
            >
              {t("Ask the tutor about this lesson")}
            </Link>
            <button
              type="button"
              disabled={lesson.done}
              onClick={() => void finish()}
              className="rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)] disabled:opacity-60"
            >
              {lesson.done ? t("Lesson done") : t("Mark lesson as done")}
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function TestView({ id, onBack }: { id: string; onBack: () => void }) {
  const { t } = useTranslation();
  const [test, setTest] = useState<StudentTest | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    fetchMyTest(id)
      .then((result) => live && setTest(result))
      .catch((exc: Error) => live && setError(exc.message));
    return () => {
      live = false;
    };
  }, [id]);

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <button type="button" onClick={onBack} className="text-sm text-[var(--primary)] hover:underline">
        ← {t("All subjects")}
      </button>
      {error && <p className="text-sm text-red-500">{error}</p>}
      {!test && !error && <div aria-busy="true">{t("Loading...")}</div>}
      {test && (
        <>
          <div>
            <p className="text-xs text-[var(--muted-foreground)]">{test.subject}</p>
            <h1 className="text-[24px] font-semibold tracking-tight">
              {t("Chapter test")}: {test.chapter.title}
            </h1>
            <p className="text-sm text-[var(--muted-foreground)]">
              {t("Your first answer to each question counts.")}
            </p>
          </div>
          <div className="space-y-3">
            {test.questions.map((question, index) => (
              <QuestionCard key={question.id} question={question} index={index} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}

export default function StudentSubjects() {
  const { t } = useTranslation();
  const [view, setView] = useState<View>({ kind: "list" });
  const [subjects, setSubjects] = useState<StudentSubject[] | null>(null);
  const [error, setError] = useState(false);

  const load = useCallback(() => {
    fetchMyCurriculum()
      .then((result) => {
        setError(false);
        setSubjects(result.subjects);
      })
      .catch(() => setError(true));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const back = () => {
    setView({ kind: "list" });
    load();
  };

  if (view.kind === "lesson") return <LessonView id={view.id} onBack={back} />;
  if (view.kind === "test") return <TestView id={view.id} onBack={back} />;

  return (
    <div className="space-y-6">
      <h1 className="text-[27px] font-semibold tracking-tight">{t("My subjects")}</h1>
      {error && <p className="text-sm text-red-500">{t("Could not load your subjects.")}</p>}
      {!error && !subjects && <div aria-busy="true">{t("Loading...")}</div>}
      {subjects && subjects.length === 0 && (
        <Empty>{t("Your teachers haven't published a curriculum yet.")}</Empty>
      )}
      {subjects?.map((subject) => (
        <section key={subject.subject} className="space-y-3">
          <div className="flex items-center gap-3">
            <h2 className="text-lg font-semibold">{subject.subject}</h2>
            <span className="w-40">
              <Bar value={subject.progress_percent} />
            </span>
            <span className="text-xs text-[var(--muted-foreground)]">
              {subject.progress_percent}%
            </span>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            {subject.chapters.map((chapter, chapterIndex) => (
              <Card
                key={chapter.id}
                title={`${chapterIndex + 1}. ${chapter.title}`}
                action={
                  <span className="text-xs text-[var(--muted-foreground)]">
                    {chapter.progress_percent}%
                  </span>
                }
              >
                {chapter.summary && (
                  <p className="mb-3 text-xs text-[var(--muted-foreground)]">{chapter.summary}</p>
                )}
                <ul className="space-y-1">
                  {chapter.lessons.map((lesson) => (
                    <li key={lesson.id}>
                      <button
                        type="button"
                        disabled={!lesson.unlocked}
                        onClick={() => setView({ kind: "lesson", id: lesson.id })}
                        className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        {lesson.done ? (
                          <Check className="h-4 w-4 text-green-600" aria-label={t("Done")} />
                        ) : lesson.unlocked ? (
                          <span className="h-4 w-4 rounded-full border border-[var(--border)]" />
                        ) : (
                          <Lock className="h-4 w-4" aria-label={t("Locked")} />
                        )}
                        <span className="flex-1 truncate">{lesson.title}</span>
                        <span className="text-xs text-[var(--muted-foreground)]">
                          {lesson.unlocked
                            ? lesson.practice_total
                              ? `${lesson.practice_answered}/${lesson.practice_total}`
                              : ""
                            : lesson.date}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
                {chapter.test.questions > 0 && (
                  <button
                    type="button"
                    disabled={!chapter.test.unlocked}
                    onClick={() => setView({ kind: "test", id: chapter.id })}
                    className="mt-3 w-full rounded-lg border border-[var(--border)] px-3 py-2 text-sm hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {chapter.test.score_percent !== null
                      ? `${t("Chapter test")}: ${chapter.test.score_percent}%`
                      : chapter.test.unlocked
                        ? t("Take the chapter test")
                        : t("Finish every lesson to unlock the chapter test")}
                  </button>
                )}
              </Card>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
