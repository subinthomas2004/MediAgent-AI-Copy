import React, { useEffect, useState } from 'react';
import {
  Bot,
  Calendar,
  CheckCircle2,
  ClipboardList,
  Download,
  FileSearch,
  LayoutDashboard,
  Plus,
  Send,
  Trash2,
  Users,
} from 'lucide-react';
import { AgentMonitorPanel } from '../components/AgentMonitorPanel';
import { Layout, NavItem } from '../components/Layout';
import { apiRequest, downloadProtectedFile } from '../services/api';
import {
  Appointment,
  ConsultationRecord,
  MedicalReport,
  PrescriptionItem,
  SymptomAssessment,
  User,
} from '../types';

interface PatientRecordBundle {
  patient: User;
  reports: MedicalReport[];
  symptom_assessments: SymptomAssessment[];
  consultations: ConsultationRecord[];
  appointments: Appointment[];
}

export const DoctorDashboard: React.FC<{ user: User; onLogout: () => void }> = ({ user, onLogout }) => {
  const [tab, setTab] = useState('appointments');
  const [stats, setStats] = useState<Record<string, number>>({});
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [patients, setPatients] = useState<User[]>([]);
  const [triageList, setTriageList] = useState<SymptomAssessment[]>([]);
  const [selectedPatientId, setSelectedPatientId] = useState<number>(0);
  const [record, setRecord] = useState<PatientRecordBundle | null>(null);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  // RAG Q&A
  const [ragQuestion, setRagQuestion] = useState('');
  const [ragResult, setRagResult] = useState<{
    answer: string;
    llm_mode: string;
    sources: Array<{ title: string; text: string; relevance_score: number }>;
  } | null>(null);

  // Manual prescription + follow-up form
  const [rxApptId, setRxApptId] = useState<number | ''>('');
  const [clinicalNotes, setClinicalNotes] = useState('');
  const [followUpInstructions, setFollowUpInstructions] = useState('');
  const [followUpDate, setFollowUpDate] = useState('');
  const [sendEmail, setSendEmail] = useState(true);
  const [rxItems, setRxItems] = useState<PrescriptionItem[]>([
    { medicine: '', dosage: '', frequency: '', duration: '', instructions: '' },
  ]);

  const loadAll = async () => {
    try {
      const [d, a, p, t] = await Promise.all([
        apiRequest<Record<string, number>>('/api/doctor/dashboard'),
        apiRequest<Appointment[]>('/api/doctor/appointments'),
        apiRequest<User[]>('/api/doctor/patients'),
        apiRequest<SymptomAssessment[]>('/api/doctor/triage-pending'),
      ]);
      setStats(d);
      setAppointments(a);
      setPatients(p);
      setTriageList(t);
      if (p.length > 0 && selectedPatientId === 0) {
        setSelectedPatientId(p[0].id);
      }
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Failed to load doctor dashboard');
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  useEffect(() => {
    if (!selectedPatientId) return;
    apiRequest<PatientRecordBundle>(`/api/doctor/patients/${selectedPatientId}`)
      .then((res) => {
        setRecord(res);
        setRagResult(null);
      })
      .catch(() => setRecord(null));
  }, [selectedPatientId]);

  const updateApptStatus = async (id: number, status: string) => {
    setBusy(true);
    try {
      await apiRequest(`/api/doctor/appointments/${id}/status`, {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      });
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  const confirmTriage = async (assessmentId: number, dept: string) => {
    setBusy(true);
    try {
      await apiRequest(`/api/doctor/triage/${assessmentId}/confirm`, {
        method: 'POST',
        body: JSON.stringify({ confirmed_department: dept, status: 'confirmed', notes: `Staff confirmed ${dept}` }),
      });
      setNotice(`Department routing confirmed as ${dept}.`);
      await loadAll();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Confirmation failed');
    } finally {
      setBusy(false);
    }
  };

  const askRag = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPatientId || !ragQuestion.trim()) return;
    setBusy(true);
    try {
      const res = await apiRequest<NonNullable<typeof ragResult>>('/api/doctor/rag/query', {
        method: 'POST',
        body: JSON.stringify({ patient_id: selectedPatientId, question: ragQuestion }),
      });
      setRagResult(res);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'RAG query failed');
    } finally {
      setBusy(false);
    }
  };

  const saveConsultation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPatientId) return;
    setBusy(true);
    setNotice('');
    try {
      const cleanRx = rxItems.filter((r) => r.medicine.trim() !== '');
      const res = await apiRequest<{ follow_up_email_sent: boolean }>('/api/doctor/consultations', {
        method: 'POST',
        body: JSON.stringify({
          appointment_id: rxApptId === '' ? null : Number(rxApptId),
          patient_id: selectedPatientId,
          clinical_notes: clinicalNotes,
          prescription_items: cleanRx,
          follow_up_instructions: followUpInstructions,
          follow_up_date: followUpDate || null,
          send_follow_up_email: sendEmail,
        }),
      });
      setClinicalNotes('');
      setFollowUpInstructions('');
      setRxItems([{ medicine: '', dosage: '', frequency: '', duration: '', instructions: '' }]);
      setNotice(
        res.follow_up_email_sent
          ? 'Prescription & follow-up instructions saved, and follow-up email dispatched.'
          : 'Consultation & manual prescription saved.',
      );
      const updated = await apiRequest<PatientRecordBundle>(`/api/doctor/patients/${selectedPatientId}`);
      setRecord(updated);
      await loadAll();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Failed to save consultation');
    } finally {
      setBusy(false);
    }
  };

  const pendingTriageCount = triageList.filter((t) => t.staff_confirmation_status === 'pending_staff_confirmation').length;

  const navItems: NavItem[] = [
    { id: 'appointments', label: 'Appointments & Overview', icon: <Calendar className="w-4 h-4" /> },
    { id: 'records', label: 'Patient Records & RAG', icon: <FileSearch className="w-4 h-4" /> },
    { id: 'prescribe', label: 'Prescriptions & Follow-Up', icon: <ClipboardList className="w-4 h-4" /> },
    { id: 'triage', label: 'Staff Triage Confirmations', icon: <CheckCircle2 className="w-4 h-4" />, badge: pendingTriageCount },
    { id: 'agents', label: 'AI Agent Governance', icon: <Bot className="w-4 h-4" /> },
  ];

  return (
    <Layout
      user={user}
      navItems={navItems}
      activeTab={tab}
      onSelectTab={setTab}
      onLogout={onLogout}
      subtitle={`Doctor Portal • ${user.doctor_profile?.department || 'Clinical'}`}
    >
      {notice && (
        <div className="mb-5 p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-sm flex items-center justify-between">
          <span>{notice}</span>
          <button onClick={() => setNotice('')} className="text-xs font-semibold">Dismiss</button>
        </div>
      )}

      {tab === 'appointments' && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-white rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">Upcoming Consultations</p>
              <p className="text-2xl font-bold text-slate-900 mt-1">{stats.upcoming_appointments ?? 0}</p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">Assigned Patients</p>
              <p className="text-2xl font-bold text-teal-700 mt-1">{stats.assigned_patients_count ?? 0}</p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">Pending Triage Reviews</p>
              <p className="text-2xl font-bold text-amber-600 mt-1">{stats.pending_triage_confirmations ?? 0}</p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">Consultations Logged</p>
              <p className="text-2xl font-bold text-slate-900 mt-1">{stats.consultations_logged ?? 0}</p>
            </div>
          </div>

          <div className="bg-white rounded-xl border border-slate-200 p-5">
            <h3 className="font-semibold text-slate-900 mb-3">Appointment Schedule</h3>
            <div className="space-y-3">
              {appointments.map((a) => (
                <div key={a.id} className="rounded-xl border border-slate-200 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <p className="font-semibold text-sm text-slate-900">{a.patient_name} • {a.appointment_date} at {a.time_slot}</p>
                    <p className="text-xs text-slate-500">{a.department} — {a.reason || 'Consultation'}</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-800 capitalize">{a.status}</span>
                    <button
                      onClick={() => {
                        if (a.patient_id) setSelectedPatientId(a.patient_id);
                        setTab('records');
                      }}
                      className="px-3 py-1.5 rounded-lg bg-teal-50 text-teal-700 text-xs font-semibold hover:bg-teal-100"
                    >
                      Open Record
                    </button>
                    {a.status !== 'completed' && a.status !== 'cancelled' && (
                      <button
                        disabled={busy}
                        onClick={() => updateApptStatus(a.id, 'confirmed')}
                        className="px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-medium hover:bg-slate-50"
                      >
                        Confirm
                      </button>
                    )}
                  </div>
                </div>
              ))}
              {appointments.length === 0 && <p className="text-sm text-slate-500">No appointments scheduled.</p>}
            </div>
          </div>
        </div>
      )}

      {(tab === 'records' || tab === 'prescribe') && (
        <div className="bg-white rounded-xl border border-slate-200 p-4 mb-6 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Users className="w-4 h-4 text-teal-600" />
            <span className="text-sm font-semibold text-slate-800">Active Patient Chart:</span>
          </div>
          <select
            value={selectedPatientId}
            onChange={(e) => setSelectedPatientId(Number(e.target.value))}
            className="px-3.5 py-2 rounded-lg border border-slate-300 text-sm min-w-[260px]"
          >
            {patients.map((p) => (
              <option key={p.id} value={p.id}>
                {p.full_name} ({p.patient_profile?.blood_group || 'N/A'})
              </option>
            ))}
          </select>
        </div>
      )}

      {tab === 'records' && record && (
        <div className="grid lg:grid-cols-2 gap-6">
          <div className="space-y-6">
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <h3 className="font-semibold text-slate-900 mb-2">{record.patient.full_name}</h3>
              <p className="text-xs text-slate-600 mb-3">
                DOB: {record.patient.patient_profile?.date_of_birth || 'N/A'} • Blood Group: {record.patient.patient_profile?.blood_group || 'N/A'} • Allergies:{' '}
                <span className="font-semibold text-rose-700">{record.patient.patient_profile?.allergies}</span>
              </p>
              <h4 className="text-sm font-semibold text-slate-800 mb-2">AI-Generated Medical Report Summaries</h4>
              <div className="space-y-3">
                {record.reports.map((r) => (
                  <div key={r.id} className="rounded-lg border border-slate-200 p-3.5 bg-slate-50/60 space-y-2">
                    <div className="flex justify-between items-center">
                      <span className="font-semibold text-xs text-slate-900">{r.title}</span>
                      <button
                        onClick={() => downloadProtectedFile(`/api/patient/reports/${r.id}/download`, r.file_name)}
                        className="inline-flex items-center gap-1 text-xs text-teal-700 font-semibold"
                      >
                        <Download className="w-3.5 h-3.5" /> PDF
                      </button>
                    </div>
                    <p className="text-xs text-slate-700 whitespace-pre-line">{r.ai_summary}</p>
                    {r.ai_key_findings?.length > 0 && (
                      <ul className="list-disc list-inside text-xs text-slate-600">
                        {r.ai_key_findings.map((k, idx) => <li key={idx}>{k}</li>)}
                      </ul>
                    )}
                  </div>
                ))}
                {record.reports.length === 0 && <p className="text-xs text-slate-500">No PDF reports uploaded yet.</p>}
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <h4 className="font-semibold text-slate-900 mb-2">Consultation History</h4>
              <div className="space-y-2.5">
                {record.consultations.map((c) => (
                  <div key={c.id} className="rounded-lg border border-slate-200 p-3 text-xs space-y-1">
                    <p className="font-semibold text-slate-900">{c.doctor_name} • {new Date(c.created_at).toLocaleDateString()}</p>
                    <p className="text-slate-700">{c.clinical_notes}</p>
                    {c.prescription_items?.map((rx, idx) => (
                      <p key={idx} className="text-emerald-800">Rx: {rx.medicine} ({rx.dosage}, {rx.frequency}, {rx.duration})</p>
                    ))}
                  </div>
                ))}
                {record.consultations.length === 0 && <p className="text-xs text-slate-500">No consultations recorded.</p>}
              </div>
            </div>
          </div>

          {/* LangChain + ChromaDB RAG Q&A */}
          <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4 h-fit">
            <div>
              <h3 className="font-semibold text-slate-900">Medical Record RAG Q&A (LangChain + ChromaDB)</h3>
              <p className="text-xs text-slate-500">
                Query uploaded PDF records for factual observations. Non-diagnostic retrieval only.
              </p>
            </div>
            <form onSubmit={askRag} className="flex gap-2">
              <input
                value={ragQuestion}
                onChange={(e) => setRagQuestion(e.target.value)}
                placeholder="e.g., What were the latest cholesterol and blood pressure values?"
                className="flex-1 px-3 py-2 rounded-lg border border-slate-300 text-sm"
              />
              <button disabled={busy} className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-sm font-semibold">
                <Send className="w-4 h-4" /> Ask RAG
              </button>
            </form>

            {ragResult && (
              <div className="space-y-3">
                <div className="rounded-lg bg-teal-50 border border-teal-200 p-3.5 text-xs text-slate-800 whitespace-pre-line">
                  <div className="flex justify-between items-center mb-1.5">
                    <strong className="text-teal-900">RAG Retrieval Answer</strong>
                    <span className="px-2 py-0.5 rounded bg-white text-teal-800 font-medium">{ragResult.llm_mode}</span>
                  </div>
                  {ragResult.answer}
                </div>
                {ragResult.sources.map((src, idx) => (
                  <div key={idx} className="rounded-lg border border-slate-200 p-2.5 text-xs bg-slate-50">
                    <p className="font-semibold text-slate-800">{src.title} (relevance {src.relevance_score})</p>
                    <p className="text-slate-600 mt-1">{src.text}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {tab === 'prescribe' && (
        <form onSubmit={saveConsultation} className="bg-white rounded-xl border border-slate-200 p-6 space-y-5 max-w-4xl">
          <div>
            <h3 className="font-semibold text-slate-900">Manual Physician Prescription & Follow-Up Instructions</h3>
            <p className="text-xs text-slate-500 mt-0.5">
              Prescriptions and treatment decisions are strictly physician-authored. AI agents never prescribe medicines independently.
            </p>
          </div>

          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Link Appointment (Optional)</label>
              <select value={rxApptId} onChange={(e) => setRxApptId(e.target.value ? Number(e.target.value) : '')} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm">
                <option value="">Standalone Consultation Note</option>
                {appointments
                  .filter((a) => a.patient_id === selectedPatientId && a.status !== 'cancelled')
                  .map((a) => (
                    <option key={a.id} value={a.id}>
                      #{a.id} — {a.appointment_date} ({a.time_slot})
                    </option>
                  ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Recommended Follow-Up Date</label>
              <input type="date" value={followUpDate} onChange={(e) => setFollowUpDate(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Clinical Notes</label>
            <textarea required rows={3} value={clinicalNotes} onChange={(e) => setClinicalNotes(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" placeholder="Clinical examination observations and assessment..." />
          </div>

          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-slate-800">Prescription Medications</label>
              <button
                type="button"
                onClick={() => setRxItems([...rxItems, { medicine: '', dosage: '', frequency: '', duration: '', instructions: '' }])}
                className="inline-flex items-center gap-1 text-xs font-semibold text-teal-700"
              >
                <Plus className="w-3.5 h-3.5" /> Add Medication
              </button>
            </div>
            {rxItems.map((item, idx) => (
              <div key={idx} className="grid grid-cols-2 sm:grid-cols-5 gap-2 items-center">
                <input placeholder="Medicine" value={item.medicine} onChange={(e) => { const c = [...rxItems]; c[idx].medicine = e.target.value; setRxItems(c); }} className="px-2.5 py-2 rounded-lg border border-slate-300 text-xs" />
                <input placeholder="Dosage (e.g. 5mg)" value={item.dosage} onChange={(e) => { const c = [...rxItems]; c[idx].dosage = e.target.value; setRxItems(c); }} className="px-2.5 py-2 rounded-lg border border-slate-300 text-xs" />
                <input placeholder="Frequency" value={item.frequency} onChange={(e) => { const c = [...rxItems]; c[idx].frequency = e.target.value; setRxItems(c); }} className="px-2.5 py-2 rounded-lg border border-slate-300 text-xs" />
                <input placeholder="Duration" value={item.duration} onChange={(e) => { const c = [...rxItems]; c[idx].duration = e.target.value; setRxItems(c); }} className="px-2.5 py-2 rounded-lg border border-slate-300 text-xs" />
                <div className="flex gap-1">
                  <input placeholder="Notes" value={item.instructions} onChange={(e) => { const c = [...rxItems]; c[idx].instructions = e.target.value; setRxItems(c); }} className="flex-1 px-2.5 py-2 rounded-lg border border-slate-300 text-xs" />
                  {rxItems.length > 1 && (
                    <button type="button" onClick={() => setRxItems(rxItems.filter((_, i) => i !== idx))} className="p-2 text-rose-600">
                      <Trash2 className="w-4 h-4" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Follow-Up Instructions</label>
            <textarea rows={2} value={followUpInstructions} onChange={(e) => setFollowUpInstructions(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" placeholder="Lifestyle, monitoring, or return instructions..." />
          </div>

          <label className="flex items-center gap-2 text-xs text-slate-700">
            <input type="checkbox" checked={sendEmail} onChange={(e) => setSendEmail(e.target.checked)} className="rounded text-teal-600" />
            Automatically send follow-up instructions email to patient via Gmail SMTP
          </label>

          <button disabled={busy} className="px-5 py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 text-white font-semibold text-sm">
            {busy ? 'Saving...' : 'Sign & Save Consultation'}
          </button>
        </form>
      )}

      {tab === 'triage' && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
          <h3 className="font-semibold text-slate-900">Patient Symptom Department Suggestions (Staff Confirmation)</h3>
          {triageList.map((t) => (
            <div key={t.id} className="rounded-xl border border-slate-200 p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
              <div className="space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-semibold text-sm text-slate-900">{t.patient_name}</span>
                  <span className="px-2 py-0.5 rounded-full text-xs bg-teal-100 text-teal-800 font-medium">
                    AI Suggestion: {t.suggested_department} ({Math.round((t.confidence_score || 0.8) * 100)}%)
                  </span>
                  <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${
                    t.staff_confirmation_status === 'pending_staff_confirmation' ? 'bg-amber-100 text-amber-800' : 'bg-emerald-100 text-emerald-800'
                  }`}>
                    {t.staff_confirmation_status.replace(/_/g, ' ')}
                  </span>
                </div>
                <p className="text-xs text-slate-600"><strong>Symptoms:</strong> {t.symptoms} ({t.severity}, {t.duration})</p>
                <p className="text-xs text-slate-500">{t.rationale}</p>
              </div>
              {t.staff_confirmation_status === 'pending_staff_confirmation' && (
                <div className="flex flex-wrap gap-2 shrink-0">
                  <button
                    disabled={busy}
                    onClick={() => confirmTriage(t.id, t.suggested_department)}
                    className="px-3.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold"
                  >
                    Confirm {t.suggested_department}
                  </button>
                  <button
                    disabled={busy}
                    onClick={() => confirmTriage(t.id, 'General Medicine')}
                    className="px-3 py-2 rounded-lg border border-slate-200 text-xs font-medium hover:bg-slate-50"
                  >
                    Route to General Medicine
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {tab === 'agents' && <AgentMonitorPanel role="doctor" />}
    </Layout>
  );
};
