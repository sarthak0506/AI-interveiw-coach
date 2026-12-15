import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { fetchJson } from "../api/client";
import AppShell from "../components/AppShell";
import MatchOverview from "../components/MatchOverview";
import PageHero from "../components/PageHero";
import { createStep } from "../components/sessionView";

const emptyQuestion = () => ({
  id: crypto.randomUUID(),
  text: "",
  type: "behavioral",
});

export default function CreateSessionPage() {
  const navigate = useNavigate();
  const [form, setForm] = useState({
    jd_text: "",
    resume_text: "",
  });
  const [questions, setQuestions] = useState([]);
  const [submitting, setSubmitting] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState("");
  const [createdSession, setCreatedSession] = useState(null);
  const [files, setFiles] = useState({ job_description: null, resume: null });
  const [analysis, setAnalysis] = useState(null);

  const updateField = (event) => {
    setForm((current) => ({ ...current, [event.target.name]: event.target.value }));
    if (event.target.name === "jd_text") setAnalysis(null);
  };

  const analyzeDocuments = async () => {
    if ((!files.job_description && !form.jd_text.trim()) || !files.resume) {
      setError("Upload your resume and paste a job description or choose a job description file.");
      return;
    }
    setError("");
    setAnalyzing(true);
    const body = new FormData();
    if (files.job_description) body.append("job_description", files.job_description);
    body.append("jd_text", form.jd_text);
    body.append("resume", files.resume);

    try {
      const result = await fetchJson("/sessions/analyze", { method: "POST", body });
      setForm((current) => ({
        ...current,
        jd_text: result.jd_text,
        resume_text: result.resume_text,
      }));
      setAnalysis(result.assessment);
      setQuestions(result.assessment.questions.map((question) => ({
        ...question,
        id: crypto.randomUUID(),
      })));
    } catch (requestError) {
      setError(`Document analysis failed: ${requestError.message}`);
    } finally {
      setAnalyzing(false);
    }
  };

  const updateQuestion = (id, field, value) => {
    setQuestions((current) =>
      current.map((question) =>
        question.id === id ? { ...question, [field]: value } : question,
      ),
    );
  };

  const removeQuestion = (id) => {
    setQuestions((current) => current.filter((question) => question.id !== id));
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    if (!questions.some((question) => question.text.trim())) {
      setError("Generate questions before creating your practice interview.");
      return;
    }
    setSubmitting(true);
    setCreatedSession(null);

    let session;
    try {
      session = await fetchJson("/sessions", {
        method: "POST",
        body: JSON.stringify({
          ...form,
          assessment: analysis,
        }),
      });
      setCreatedSession(session);
    } catch (requestError) {
      setError(`Session creation failed: ${requestError.message}`);
      setSubmitting(false);
      return;
    }

    const questionsToCreate = questions.filter((question) => question.text.trim());
    for (let index = 0; index < questionsToCreate.length; index += 1) {
      const question = questionsToCreate[index];
      try {
        await fetchJson(`/sessions/${session.id}/questions`, {
          method: "POST",
          body: JSON.stringify({
            text: question.text.trim(),
            type: question.type,
            order: index,
          }),
        });
      } catch (requestError) {
        setError(
          `The session was created, but question ${index + 1} of ${questionsToCreate.length} failed: ${requestError.message}. ` +
            "The session is saved; review it from the dashboard before trying again.",
        );
        setSubmitting(false);
        return;
      }
    }

    navigate(`/practice/${session.id}`, {
      replace: true,
      state: { sessionId: session.id },
    });
  };

  const step = createStep({ analysis, questions });
  const pickFile = (key) => (event) => {
    setFiles((current) => ({ ...current, [key]: event.target.files?.[0] || null }));
    setAnalysis(null);
  };

  return (
    <AppShell>
      <PageHero
        back={{ to: "/dashboard", label: "Back to my practice" }}
        title="Create practice interview"
        subtitle="Upload a role and your resume, review the AI match, then practice the questions it drafts."
      >
        <StepBar step={step} />
      </PageHero>

      {error && (
        <div role="alert" className="mb-6 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <p>{error}</p>
          {createdSession && (
            <Link to="/dashboard" className="mt-3 inline-block font-semibold underline">Go to dashboard</Link>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-6">
        <section className="rounded-3xl bg-white p-6 shadow-panel ring-1 ring-slate-200 sm:p-7">
          <SectionTitle number={1} title="Role and resume" subtitle="PDF, DOCX or TXT, up to 8 MB each." />
          <div className="mt-5 grid gap-4 sm:grid-cols-2">
            <FileTile id="resume_file" label="Your resume" hint="Required" required file={files.resume} onChange={pickFile("resume")} icon={<UserIcon />} />
            <FileTile id="job_description_file" label="Job description file" hint="Optional if you paste it below" file={files.job_description} onChange={pickFile("job_description")} icon={<BriefcaseIcon />} />
          </div>
          <label htmlFor="jd_text" className="field-label mt-5">Or paste the job description</label>
          <textarea
            id="jd_text"
            name="jd_text"
            required
            rows={7}
            value={form.jd_text}
            onChange={updateField}
            className="field-input resize-y"
            placeholder="Paste the complete job description here…"
          />
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={analyzeDocuments}
              disabled={analyzing || submitting || (!files.job_description && !form.jd_text.trim()) || !files.resume}
              className="btn-primary px-5 py-3 text-base"
            >
              <SparkleIcon /> {analyzing ? "Reviewing your documents…" : "Generate questions with AI"}
            </button>
            {!files.resume && <p className="text-sm text-slate-500">Add your resume to continue.</p>}
          </div>
        </section>

        {analysis && (
          <section className="rounded-3xl bg-white p-6 shadow-panel ring-1 ring-slate-200 sm:p-7">
            <SectionTitle number={2} title="Your AI match" subtitle="How your resume lines up with this role." />
            <div className="mt-5"><MatchOverview score={analysis.score} report={analysis} /></div>
          </section>
        )}

        <section className="rounded-3xl bg-white p-6 shadow-panel ring-1 ring-slate-200 sm:p-7">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <SectionTitle number={analysis ? 3 : 2} title="Questions" subtitle="Drafted from your resume and the role. Edit, add or remove before you practice." />
            <button type="button" onClick={() => setQuestions((current) => [...current, emptyQuestion()])} className="btn-secondary shrink-0">
              + Add question
            </button>
          </div>

          <div className="mt-5 space-y-3">
            {questions.length === 0 ? (
              <p className="rounded-2xl border-2 border-dashed border-slate-200 p-6 text-center text-sm text-slate-500">
                Add your resume and the job description, then click <span className="font-semibold text-brand-700">Generate questions with AI</span>.
              </p>
            ) : (
              questions.map((question, index) => (
                <div key={question.id} className="grid gap-3 rounded-2xl border border-slate-200 bg-slate-50 p-4 sm:grid-cols-[auto_1fr_180px_auto] sm:items-end">
                  <span className="hidden h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-violet-500 text-sm font-bold text-white shadow-glow sm:flex">{index + 1}</span>
                  <div>
                    <label htmlFor={`question-${question.id}`} className="field-label">Question {index + 1}</label>
                    <input
                      id={`question-${question.id}`}
                      value={question.text}
                      onChange={(event) => updateQuestion(question.id, "text", event.target.value)}
                      className="field-input"
                      placeholder="Tell me about a challenging project…"
                    />
                  </div>
                  <div>
                    <label htmlFor={`type-${question.id}`} className="field-label">Type</label>
                    <select
                      id={`type-${question.id}`}
                      value={question.type}
                      onChange={(event) => updateQuestion(question.id, "type", event.target.value)}
                      className="field-input"
                    >
                      <option value="behavioral">Behavioral</option>
                      <option value="technical">Technical</option>
                      <option value="resume_deep_dive">Resume deep dive</option>
                      <option value="depth_probe">Depth probe</option>
                      <option value="gap_check">Gap check</option>
                    </select>
                  </div>
                  <button
                    type="button"
                    onClick={() => removeQuestion(question.id)}
                    className="rounded-xl px-3 py-2.5 text-sm font-semibold text-red-700 transition hover:bg-red-50"
                    aria-label={`Remove question ${index + 1}`}
                  >
                    Remove
                  </button>
                </div>
              ))
            )}
          </div>
        </section>

        <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
          <Link to="/dashboard" className="btn-secondary">Cancel</Link>
          <button type="submit" disabled={submitting || analyzing || Boolean(createdSession) || !questions.some((question) => question.text.trim())} className="btn-primary px-5 py-3 text-base">
            {submitting ? "Saving practice…" : "Create practice interview"} <span aria-hidden="true">→</span>
          </button>
        </div>
      </form>
    </AppShell>
  );
}

const STEPS = ["Upload role and resume", "Review AI match", "Practice questions"];

function StepBar({ step }) {
  return (
    <ol className="mt-6 flex flex-wrap gap-2" aria-label="Progress">
      {STEPS.map((label, index) => {
        const number = index + 1;
        const done = number < step;
        const current = number === step;
        return (
          <li key={label} aria-current={current ? "step" : undefined}
            className={`flex items-center gap-2 rounded-full py-1.5 pl-1.5 pr-3.5 text-sm ${current ? "bg-white font-semibold text-brand-700 shadow-lg" : done ? "bg-white/25 text-white" : "bg-white/10 text-indigo-100"}`}>
            <span className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold ${current ? "bg-gradient-to-br from-brand-600 to-violet-600 text-white" : done ? "bg-emerald-400 text-emerald-950" : "bg-white/20 text-white"}`}>
              {done ? "✓" : number}
            </span>
            {label}
          </li>
        );
      })}
    </ol>
  );
}

function SectionTitle({ number, title, subtitle }) {
  return (
    <div className="flex items-start gap-3">
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-brand-100 text-sm font-bold text-brand-700">{number}</span>
      <div>
        <h2 className="text-lg font-bold text-slate-900">{title}</h2>
        {subtitle && <p className="text-sm text-slate-500">{subtitle}</p>}
      </div>
    </div>
  );
}

function formatSize(bytes) {
  return bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function FileTile({ id, label, hint, required = false, file, onChange, icon }) {
  return (
    <label htmlFor={id}
      className={`flex min-w-0 cursor-pointer items-center gap-3 rounded-2xl border-2 border-dashed p-3.5 transition sm:gap-4 sm:p-4 focus-within:ring-2 focus-within:ring-brand-500 focus-within:ring-offset-2 ${file ? "border-emerald-300 bg-emerald-50" : "border-brand-200 bg-brand-50/50 hover:border-brand-400 hover:bg-brand-50"}`}>
      <span className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl text-white shadow-glow ${file ? "bg-emerald-500" : "bg-gradient-to-br from-brand-500 to-fuchsia-500"}`}>
        {file ? <CheckIcon /> : icon}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block font-semibold text-slate-900">{label}{required && <span className="text-rose-600"> *</span>}</span>
        <span className={`block truncate text-xs ${file ? "font-medium text-emerald-800" : "text-slate-500"}`}>{file ? `${file.name} · ${formatSize(file.size)}` : hint}</span>
      </span>
      <span className="hidden shrink-0 rounded-lg bg-white px-3 py-1.5 text-xs font-semibold text-brand-700 shadow-sm ring-1 ring-brand-200 sm:inline">{file ? "Change" : "Choose file"}</span>
      <input id={id} type="file" accept=".pdf,.docx,.txt" onChange={onChange} className="sr-only" aria-label={`${label}${required ? " (required)" : " (optional)"}`} />
    </label>
  );
}

const iconProps = { width: 22, height: 22, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true };
const UserIcon = () => <svg {...iconProps}><circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" /></svg>;
const BriefcaseIcon = () => <svg {...iconProps}><rect x="3" y="7" width="18" height="13" rx="2" /><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 13h18" /></svg>;
const CheckIcon = () => <svg {...iconProps}><path d="M5 12l5 5L20 7" /></svg>;
const SparkleIcon = () => <svg {...iconProps} width={18} height={18}><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z" /></svg>;
