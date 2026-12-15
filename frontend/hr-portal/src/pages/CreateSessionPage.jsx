import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { fetchJson } from "../api/client";
import AppShell from "../components/AppShell";
import MatchOverview from "../components/MatchOverview";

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

  return (
    <AppShell>
      <div className="mb-8">
        <Link to="/dashboard" className="text-sm font-medium text-brand-700 hover:underline">
          ← Back to my practice
        </Link>
        <h1 className="mt-3 text-2xl font-bold tracking-tight text-slate-900">
          Create practice interview
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Upload a role and resume, review the AI match, then practice the questions it drafts.
        </p>
      </div>

      {error && (
        <div role="alert" className="mb-6 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <p>{error}</p>
          {createdSession && (
            <Link to="/dashboard" className="mt-3 inline-block font-semibold underline">
              Go to dashboard
            </Link>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-6">
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-panel">
          <h2 className="text-lg font-semibold text-slate-900">Role and resume</h2>
          <div className="mt-5 grid gap-5 sm:grid-cols-2">
            <div>
              <label htmlFor="job_description_file" className="field-label">Job description file (optional if pasted below)</label>
              <input
                id="job_description_file"
                type="file"
                accept=".pdf,.docx,.txt"
                onChange={(event) => {
                  setFiles((current) => ({ ...current, job_description: event.target.files?.[0] || null }));
                  setAnalysis(null);
                }}
                className="field-input file:mr-3 file:border-0 file:bg-transparent file:text-sm file:font-semibold"
              />
            </div>
            <div>
              <label htmlFor="resume_file" className="field-label">Resume file</label>
              <input
                id="resume_file"
                type="file"
                accept=".pdf,.docx,.txt"
                onChange={(event) => {
                  setFiles((current) => ({ ...current, resume: event.target.files?.[0] || null }));
                  setAnalysis(null);
                }}
                className="field-input file:mr-3 file:border-0 file:bg-transparent file:text-sm file:font-semibold"
              />
            </div>
            <div className="sm:col-span-2 flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={analyzeDocuments}
                disabled={analyzing || submitting || (!files.job_description && !form.jd_text.trim()) || !files.resume}
                className="btn-primary"
              >
                {analyzing ? "Reviewing documents…" : "Generate questions with AI"}
              </button>
              <p className="text-sm text-slate-500">PDF, DOCX, or TXT; 8 MB max per file.</p>
            </div>
            {analysis && (
              <div className="sm:col-span-2">
                <MatchOverview score={analysis.score} report={analysis} />
              </div>
            )}
            <div className="sm:col-span-2">
              <label htmlFor="jd_text" className="field-label">Job description</label>
              <textarea
                id="jd_text"
                name="jd_text"
                required
                rows={8}
                value={form.jd_text}
                onChange={updateField}
                className="field-input resize-y"
                placeholder="Paste the complete job description here…"
              />
            </div>
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-panel">
          <div className="flex items-center justify-between gap-4">
            <div>
              <h2 className="text-lg font-semibold text-slate-900">Questions</h2>
              <p className="mt-1 text-sm text-slate-500">AI drafts questions from your resume and job description. Review or edit them before practice.</p>
            </div>
            <button
              type="button"
              onClick={() => setQuestions((current) => [...current, emptyQuestion()])}
              className="btn-secondary shrink-0"
            >
              Add question
            </button>
          </div>

          <div className="mt-5 space-y-4">
            {questions.length === 0 ? (
              <p className="rounded-lg border border-dashed border-slate-300 p-5 text-center text-sm text-slate-500">
                Upload your resume, paste the job description, then click Generate questions with AI.
              </p>
            ) : (
              questions.map((question, index) => (
                <div
                  key={question.id}
                  className="grid gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:grid-cols-[1fr_180px_auto] sm:items-end"
                >
                  <div>
                    <label htmlFor={`question-${question.id}`} className="field-label">
                      Question {index + 1}
                    </label>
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
                    className="rounded-lg px-3 py-2.5 text-sm font-semibold text-red-700 transition hover:bg-red-50"
                    aria-label={`Remove question ${index + 1}`}
                  >
                    Remove
                  </button>
                </div>
              ))
            )}
          </div>
        </section>

        <div className="flex justify-end gap-3">
          <Link to="/dashboard" className="btn-secondary">Cancel</Link>
          <button type="submit" disabled={submitting || analyzing || Boolean(createdSession) || !questions.some((question) => question.text.trim())} className="btn-primary">
            {submitting ? "Saving practice…" : "Create practice interview"}
          </button>
        </div>
      </form>
    </AppShell>
  );
}
