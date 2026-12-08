"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  classLabel,
  draftCurriculum,
  fetchCurriculum,
  fetchCurriculumList,
  publishCurriculum,
  saveCurriculum,
  type Curriculum,
  type CurriculumChapter,
  type CurriculumLesson,
  type CurriculumQuestion,
  type CurriculumSummary,
  type SchoolNames,
} from "@/lib/school-api";

import { Card, Empty } from "./ui";

const input =
  "w-full rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-sm";

function blankQuestion(): CurriculumQuestion {
  return { level: "easy", question: "", options: ["", "", "", ""], answer_index: 0, explanation: "" };
}

function blankLesson(): CurriculumLesson {
  return { title: "", date: "", objectives: [], notes: "", practice: [] };
}

function blankChapter(): CurriculumChapter {
  return { title: "", summary: "", lessons: [blankLesson()], test: [] };
}

function QuestionsEditor({
  questions,
  onChange,
}: {
  questions: CurriculumQuestion[];
  onChange: (next: CurriculumQuestion[]) => void;
}) {
  const { t } = useTranslation();
  const update = (index: number, patch: Partial<CurriculumQuestion>) =>
    onChange(questions.map((q, i) => (i === index ? { ...q, ...patch } : q)));
  return (
    <div className="space-y-2">
      {questions.map((question, index) => (
        <div key={question.id ?? index} className="space-y-2 rounded-lg border border-[var(--border)] p-3">
          <div className="flex gap-2">
            <select
              aria-label={t("Level")}
              value={question.level}
              onChange={(event) =>
                update(index, { level: event.target.value as CurriculumQuestion["level"] })
              }
              className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-sm"
            >
              <option value="easy">{t("Easy")}</option>
              <option value="medium">{t("Medium")}</option>
              <option value="hard">{t("Hard")}</option>
            </select>
            <input
              aria-label={t("Question")}
              className={input}
              value={question.question}
              placeholder={t("Question")}
              onChange={(event) => update(index, { question: event.target.value })}
            />
            <button
              type="button"
              onClick={() => onChange(questions.filter((_, i) => i !== index))}
              className="text-xs text-red-500"
            >
              {t("Remove")}
            </button>
          </div>
          <div className="grid gap-1.5 md:grid-cols-2">
            {question.options.map((option, optionIndex) => (
              <label key={optionIndex} className="flex items-center gap-2 text-sm">
                <input
                  type="radio"
                  name={`answer-${question.id ?? index}-${question.question.length}`}
                  checked={question.answer_index === optionIndex}
                  onChange={() => update(index, { answer_index: optionIndex })}
                  aria-label={t("Correct answer")}
                />
                <input
                  className={input}
                  value={option}
                  placeholder={`${t("Option")} ${optionIndex + 1}`}
                  onChange={(event) =>
                    update(index, {
                      options: question.options.map((o, i) =>
                        i === optionIndex ? event.target.value : o,
                      ),
                    })
                  }
                />
              </label>
            ))}
          </div>
          <input
            className={input}
            value={question.explanation}
            placeholder={t("Explanation")}
            onChange={(event) => update(index, { explanation: event.target.value })}
          />
        </div>
      ))}
      <button
        type="button"
        onClick={() => onChange([...questions, blankQuestion()])}
        className="text-xs text-[var(--primary)] hover:underline"
      >
        + {t("Add question")}
      </button>
    </div>
  );
}

function LessonEditor({
  lesson,
  index,
  onChange,
  onRemove,
}: {
  lesson: CurriculumLesson;
  index: number;
  onChange: (next: CurriculumLesson) => void;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(!lesson.title);
  return (
    <div className="rounded-lg border border-[var(--border)]">
      <div className="flex items-center gap-2 p-2">
        <span className="w-6 text-right text-xs text-[var(--muted-foreground)]">{index + 1}</span>
        <input
          aria-label={t("Lesson title")}
          className={input}
          value={lesson.title}
          placeholder={t("Lesson title")}
          onChange={(event) => onChange({ ...lesson, title: event.target.value })}
        />
        <input
          type="date"
          aria-label={t("Lesson date")}
          className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 py-1.5 text-sm"
          value={lesson.date}
          onChange={(event) => onChange({ ...lesson, date: event.target.value })}
        />
        <button
          type="button"
          onClick={() => setOpen(!open)}
          className="whitespace-nowrap text-xs text-[var(--primary)]"
        >
          {open ? t("Close") : t("Edit")} ({lesson.practice.length})
        </button>
        <button type="button" onClick={onRemove} className="text-xs text-red-500">
          {t("Remove")}
        </button>
      </div>
      {open && (
        <div className="space-y-3 border-t border-[var(--border)] p-3">
          <label className="block text-xs text-[var(--muted-foreground)]">
            {t("Objectives (one per line)")}
            <textarea
              className={`${input} mt-1`}
              rows={3}
              value={lesson.objectives.join("\n")}
              onChange={(event) =>
                onChange({ ...lesson, objectives: event.target.value.split("\n") })
              }
            />
          </label>
          <label className="block text-xs text-[var(--muted-foreground)]">
            {t("Notes for students (markdown)")}
            <textarea
              className={`${input} mt-1 font-mono`}
              rows={8}
              value={lesson.notes}
              onChange={(event) => onChange({ ...lesson, notes: event.target.value })}
            />
          </label>
          <div>
            <h4 className="mb-1 text-xs font-medium">{t("Practice questions")}</h4>
            <QuestionsEditor
              questions={lesson.practice}
              onChange={(practice) => onChange({ ...lesson, practice })}
            />
          </div>
        </div>
      )}
    </div>
  );
}

function Editor({
  curriculum,
  onChange,
}: {
  curriculum: Curriculum;
  onChange: (next: Curriculum) => void;
}) {
  const { t } = useTranslation();
  const setChapter = (index: number, chapter: CurriculumChapter) =>
    onChange({
      ...curriculum,
      chapters: curriculum.chapters.map((c, i) => (i === index ? chapter : c)),
    });
  return (
    <div className="space-y-3">
      {curriculum.chapters.map((chapter, chapterIndex) => (
        <Card
          key={chapter.id ?? chapterIndex}
          title={`${t("Chapter")} ${chapterIndex + 1}`}
          action={
            <button
              type="button"
              onClick={() =>
                onChange({
                  ...curriculum,
                  chapters: curriculum.chapters.filter((_, i) => i !== chapterIndex),
                })
              }
              className="text-xs text-red-500"
            >
              {t("Remove chapter")}
            </button>
          }
        >
          <div className="space-y-2">
            <input
              aria-label={t("Chapter title")}
              className={input}
              value={chapter.title}
              placeholder={t("Chapter title")}
              onChange={(event) => setChapter(chapterIndex, { ...chapter, title: event.target.value })}
            />
            <input
              aria-label={t("Summary")}
              className={input}
              value={chapter.summary}
              placeholder={t("Summary")}
              onChange={(event) => setChapter(chapterIndex, { ...chapter, summary: event.target.value })}
            />
            {chapter.lessons.map((lesson, lessonIndex) => (
              <LessonEditor
                key={lesson.id ?? lessonIndex}
                lesson={lesson}
                index={lessonIndex}
                onChange={(next) =>
                  setChapter(chapterIndex, {
                    ...chapter,
                    lessons: chapter.lessons.map((l, i) => (i === lessonIndex ? next : l)),
                  })
                }
                onRemove={() =>
                  setChapter(chapterIndex, {
                    ...chapter,
                    lessons: chapter.lessons.filter((_, i) => i !== lessonIndex),
                  })
                }
              />
            ))}
            <button
              type="button"
              onClick={() =>
                setChapter(chapterIndex, { ...chapter, lessons: [...chapter.lessons, blankLesson()] })
              }
              className="text-xs text-[var(--primary)] hover:underline"
            >
              + {t("Add lesson")}
            </button>
            <details>
              <summary className="cursor-pointer text-xs font-medium">
                {t("Chapter test")} ({chapter.test.length})
              </summary>
              <div className="mt-2">
                <QuestionsEditor
                  questions={chapter.test}
                  onChange={(test) => setChapter(chapterIndex, { ...chapter, test })}
                />
              </div>
            </details>
          </div>
        </Card>
      ))}
      <button
        type="button"
        onClick={() => onChange({ ...curriculum, chapters: [...curriculum.chapters, blankChapter()] })}
        className="rounded-lg border border-dashed border-[var(--border)] px-3 py-2 text-sm"
      >
        + {t("Add chapter")}
      </button>
    </div>
  );
}

function clean(curriculum: Curriculum): Curriculum {
  return {
    ...curriculum,
    chapters: curriculum.chapters.map((chapter) => ({
      ...chapter,
      lessons: chapter.lessons.map((lesson) => ({
        ...lesson,
        objectives: lesson.objectives.map((o) => o.trim()).filter(Boolean),
      })),
    })),
  };
}

export default function CurriculumEditor() {
  const { t } = useTranslation();
  const [classes, setClasses] = useState<string[]>([]);
  const [list, setList] = useState<CurriculumSummary[]>([]);
  const [classId, setClassId] = useState("");
  const [schools, setSchools] = useState<SchoolNames | undefined>();
  const [subject, setSubject] = useState("");
  const [draftForm, setDraftForm] = useState({
    board: "CBSE",
    chapters: 6,
    lessons_per_chapter: 4,
    lessons_per_week: 3,
    start_date: "",
    notes: "",
  });
  const [curriculum, setCurriculum] = useState<Curriculum | null>(null);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");

  const refresh = () =>
    fetchCurriculumList()
      .then((result) => {
        setClasses(result.classes);
        setSchools(result.schools);
        setList(result.curricula);
        setClassId((current) => current || result.classes[0] || "");
      })
      .catch(() => setMessage(t("Could not load curricula.")));

  useEffect(() => {
    void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const run = async (label: string, action: () => Promise<Curriculum>, done: string) => {
    setBusy(label);
    setMessage("");
    try {
      const result = await action();
      setCurriculum(result);
      setMessage(done);
      void refresh();
    } catch (exc) {
      setMessage(exc instanceof Error ? exc.message : t("Something went wrong."));
    } finally {
      setBusy("");
    }
  };

  const open = (item: { class: string; subject: string }) =>
    run("open", () => fetchCurriculum(item.class, item.subject), "");

  return (
    <div className="space-y-6">
      <h1 className="text-[27px] font-semibold tracking-tight">{t("Class curriculum")}</h1>
      {message && <p className="text-sm text-[var(--muted-foreground)]">{message}</p>}

      {!curriculum && (
        <div className="grid gap-3 lg:grid-cols-2">
          <Card title={t("Curricula")}>
            {list.length === 0 ? (
              <Empty>{t("No curriculum yet. Draft one with AI.")}</Empty>
            ) : (
              <ul className="space-y-1 text-sm">
                {list.map((item) => (
                  <li key={`${item.class}-${item.subject}`}>
                    <button
                      type="button"
                      onClick={() => void open(item)}
                      className="flex w-full items-center gap-3 rounded-lg px-2 py-1.5 text-left hover:bg-[var(--muted)]"
                    >
                      <span className="min-w-16 text-[var(--muted-foreground)]">
                        {classLabel(item.class, schools)}
                      </span>
                      <span className="flex-1">{item.subject}</span>
                      <span className="text-xs text-[var(--muted-foreground)]">
                        {item.chapters} {t("chapters")} · {item.lessons} {t("lessons")}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-xs ${
                          item.status === "published"
                            ? "bg-green-500/10 text-green-700"
                            : "bg-[var(--muted)]"
                        }`}
                      >
                        {item.status === "published" ? t("Published") : t("Draft")}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title={t("Draft a curriculum with AI")}>
            <div className="space-y-2 text-sm">
              <div className="grid grid-cols-2 gap-2">
                <label className="text-xs text-[var(--muted-foreground)]">
                  {t("Class")}
                  <select
                    className={`${input} mt-1`}
                    value={classId}
                    onChange={(event) => setClassId(event.target.value)}
                  >
                    {classes.map((item) => (
                      <option key={item} value={item}>
                        {classLabel(item, schools)}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="text-xs text-[var(--muted-foreground)]">
                  {t("Subject")}
                  <input
                    className={`${input} mt-1`}
                    value={subject}
                    placeholder={t("e.g. Science")}
                    onChange={(event) => setSubject(event.target.value)}
                  />
                </label>
                <label className="text-xs text-[var(--muted-foreground)]">
                  {t("Board")}
                  <select
                    className={`${input} mt-1`}
                    value={draftForm.board}
                    onChange={(event) => setDraftForm({ ...draftForm, board: event.target.value })}
                  >
                    {["CBSE", "ICSE", "IB", "Cambridge", "State board"].map((board) => (
                      <option key={board}>{board}</option>
                    ))}
                  </select>
                </label>
                <label className="text-xs text-[var(--muted-foreground)]">
                  {t("First lesson date")}
                  <input
                    type="date"
                    className={`${input} mt-1`}
                    value={draftForm.start_date}
                    onChange={(event) => setDraftForm({ ...draftForm, start_date: event.target.value })}
                  />
                </label>
                {(
                  [
                    ["chapters", "Chapters"],
                    ["lessons_per_chapter", "Lessons per chapter"],
                    ["lessons_per_week", "Lessons per week"],
                  ] as const
                ).map(([key, label]) => (
                  <label key={key} className="text-xs text-[var(--muted-foreground)]">
                    {t(label)}
                    <input
                      type="number"
                      min={1}
                      max={15}
                      className={`${input} mt-1`}
                      value={draftForm[key]}
                      onChange={(event) =>
                        setDraftForm({ ...draftForm, [key]: Number(event.target.value) || 1 })
                      }
                    />
                  </label>
                ))}
              </div>
              <label className="block text-xs text-[var(--muted-foreground)]">
                {t("Notes for the AI (optional)")}
                <textarea
                  className={`${input} mt-1`}
                  rows={2}
                  value={draftForm.notes}
                  placeholder={t("e.g. Term 1 only; include activities")}
                  onChange={(event) => setDraftForm({ ...draftForm, notes: event.target.value })}
                />
              </label>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={!classId || !subject.trim() || Boolean(busy)}
                  onClick={() =>
                    void run(
                      "draft",
                      () => draftCurriculum(classId, subject.trim(), draftForm),
                      t("Draft ready. Review it, then publish."),
                    )
                  }
                  className="rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)] disabled:opacity-60"
                >
                  {busy === "draft" ? t("Drafting… this can take a minute") : t("Draft with AI")}
                </button>
                <button
                  type="button"
                  disabled={!classId || !subject.trim() || Boolean(busy)}
                  onClick={() =>
                    setCurriculum({
                      class: classId,
                      subject: subject.trim(),
                      board: draftForm.board,
                      grade: "",
                      status: "draft",
                      chapters: [blankChapter()],
                    })
                  }
                  className="rounded-lg border border-[var(--border)] px-4 py-2 text-sm disabled:opacity-60"
                >
                  {t("Start empty")}
                </button>
              </div>
            </div>
          </Card>
        </div>
      )}

      {curriculum && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <button
                type="button"
                onClick={() => setCurriculum(null)}
                className="text-sm text-[var(--primary)] hover:underline"
              >
                ← {t("All curricula")}
              </button>
              <h2 className="text-lg font-semibold">
                {classLabel(curriculum.class, schools)} · {curriculum.subject}{" "}
                <span className="text-sm font-normal text-[var(--muted-foreground)]">
                  ({curriculum.status === "published" ? t("Published") : t("Draft")})
                </span>
              </h2>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={Boolean(busy)}
                onClick={() =>
                  void run("save", () => saveCurriculum(clean(curriculum)), t("Saved."))
                }
                className="rounded-lg border border-[var(--border)] px-4 py-2 text-sm"
              >
                {t("Save")}
              </button>
              <button
                type="button"
                disabled={Boolean(busy)}
                onClick={() =>
                  void run(
                    "publish",
                    async () => {
                      await saveCurriculum(clean(curriculum));
                      return publishCurriculum(
                        curriculum.class,
                        curriculum.subject,
                        curriculum.status !== "published",
                      );
                    },
                    curriculum.status === "published"
                      ? t("Unpublished. Students no longer see it.")
                      : t("Published. Students in this class can see it now."),
                  )
                }
                className="rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)]"
              >
                {curriculum.status === "published" ? t("Unpublish") : t("Save and publish")}
              </button>
            </div>
          </div>
          <Editor curriculum={curriculum} onChange={setCurriculum} />
        </div>
      )}
    </div>
  );
}
