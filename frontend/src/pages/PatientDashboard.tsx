import React, { useEffect, useState } from 'react';
import {
  Activity,
  Calendar,
  CreditCard,
  Download,
  FileText,
  History,
  LayoutDashboard,
  RefreshCw,
  Stethoscope,
  Upload,
} from 'lucide-react';
import { Layout, NavItem } from '../components/Layout';
import { apiRequest, downloadProtectedFile } from '../services/api';
import {
  Appointment,
  Bill,
  ConsultationRecord,
  MedicalReport,
  SymptomAssessment,
  User,
} from '../types';

interface DoctorInfo {
  doctor_id: number;
  full_name: string;
  department: string;
  specialization: string;
  experience_years: number;
  consultation_fee: number;
  available_days: string[];
  slot_start: string;
  slot_end: string;
  bio: string;
}

export const PatientDashboard: React.FC<{ user: User; onLogout: () => void }> = ({ user, onLogout }) => {
  const [tab, setTab] = useState('overview');
  const [summary, setSummary] = useState<{
    upcoming_appointments: number;
    total_reports: number;
    pending_confirmations: number;
    pending_bill_total: number;
  } | null>(null);
  const [reports, setReports] = useState<MedicalReport[]>([]);
  const [symptomsList, setSymptomsList] = useState<SymptomAssessment[]>([]);
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [doctors, setDoctors] = useState<DoctorInfo[]>([]);
  const [history, setHistory] = useState<ConsultationRecord[]>([]);
  const [bills, setBills] = useState<Bill[]>([]);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  // Symptom intake form
  const [symptomsText, setSymptomsText] = useState('');
  const [severity, setSeverity] = useState('moderate');
  const [duration, setDuration] = useState('3 days');

  // PDF upload form
  const [reportTitle, setReportTitle] = useState('');
  const [reportType, setReportType] = useState('Lab Report');
  const [pdfFile, setPdfFile] = useState<File | null>(null);

  // Booking form
  const [selectedDept, setSelectedDept] = useState('');
  const [selectedDoctorId, setSelectedDoctorId] = useState<number>(0);
  const [bookingDate, setBookingDate] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    return d.toISOString().slice(0, 10);
  });
  const [slots, setSlots] = useState<Array<{ time: string; available: boolean }>>([]);
  const [selectedSlot, setSelectedSlot] = useState('');
  const [reason, setReason] = useState('');

  // Reschedule state
  const [rescheduleId, setRescheduleId] = useState<number | null>(null);
  const [rescheduleDate, setRescheduleDate] = useState('');
  const [rescheduleSlot, setRescheduleSlot] = useState('');

  const loadData = async () => {
    try {
      const [dash, rep, sym, appts, docs, hist, bl] = await Promise.all([
        apiRequest<typeof summary>('/api/patient/dashboard'),
        apiRequest<MedicalReport[]>('/api/patient/reports'),
        apiRequest<SymptomAssessment[]>('/api/patient/symptoms'),
        apiRequest<Appointment[]>('/api/patient/appointments'),
        apiRequest<DoctorInfo[]>('/api/patient/doctors'),
        apiRequest<ConsultationRecord[]>('/api/patient/history'),
        apiRequest<Bill[]>('/api/patient/bills'),
      ]);
      setSummary(dash);
      setReports(rep);
      setSymptomsList(sym);
      setAppointments(appts);
      setDoctors(docs);
      if (docs.length > 0 && selectedDoctorId === 0) {
        setSelectedDoctorId(docs[0].doctor_id);
      }
      setHistory(hist);
      setBills(bl);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Failed to load patient data');
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  useEffect(() => {
    if (!selectedDoctorId || !bookingDate) return;
    apiRequest<{ slots: Array<{ time: string; available: boolean }> }>(
      `/api/patient/doctors/${selectedDoctorId}/availability?target_date=${bookingDate}`,
    )
      .then((res) => {
        setSlots(res.slots);
        const firstAvail = res.slots.find((s) => s.available);
        setSelectedSlot(firstAvail ? firstAvail.time : '');
      })
      .catch(() => setSlots([]));
  }, [selectedDoctorId, bookingDate]);

  const handleUploadReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pdfFile) return;
    setBusy(true);
    setNotice('');
    try {
      const fd = new FormData();
      fd.append('title', reportTitle);
      fd.append('report_type', reportType);
      fd.append('file', pdfFile);
      await apiRequest('/api/patient/reports/upload', { method: 'POST', body: fd });
      setReportTitle('');
      setPdfFile(null);
      setNotice('PDF report uploaded, indexed in ChromaDB RAG, and summarized by AI.');
      await loadData();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Upload failed');
    } finally {
      setBusy(false);
    }
  };

  const handleSymptomSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setNotice('');
    try {
      const res = await apiRequest<{ suggested_department: string; llm_mode: string }>('/api/patient/symptoms', {
        method: 'POST',
        body: JSON.stringify({ symptoms: symptomsText, severity, duration }),
      });
      setSymptomsText('');
      setNotice(
        `Multi-agent triage suggested "${res.suggested_department}" (${res.llm_mode}) and queued it for hospital staff confirmation.`,
      );
      await loadData();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Symptom intake failed');
    } finally {
      setBusy(false);
    }
  };

  const handleBookAppointment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedSlot) return;
    setBusy(true);
    setNotice('');
    try {
      await apiRequest('/api/patient/appointments', {
        method: 'POST',
        body: JSON.stringify({
          doctor_id: selectedDoctorId,
          appointment_date: bookingDate,
          time_slot: selectedSlot,
          reason,
        }),
      });
      setReason('');
      setNotice('Appointment booked and confirmation email logged.');
      await loadData();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Booking failed');
    } finally {
      setBusy(false);
    }
  };

  const handleReschedule = async (apptId: number) => {
    if (!rescheduleDate || !rescheduleSlot) return;
    setBusy(true);
    try {
      await apiRequest(`/api/patient/appointments/${apptId}/reschedule`, {
        method: 'PATCH',
        body: JSON.stringify({ appointment_date: rescheduleDate, time_slot: rescheduleSlot }),
      });
      setRescheduleId(null);
      setNotice('Appointment rescheduled and updated confirmation dispatched.');
      await loadData();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Reschedule failed');
    } finally {
      setBusy(false);
    }
  };

  const handleCancel = async (apptId: number) => {
    setBusy(true);
    try {
      await apiRequest(`/api/patient/appointments/${apptId}/cancel`, { method: 'PATCH' });
      setNotice('Appointment cancelled.');
      await loadData();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Cancel failed');
    } finally {
      setBusy(false);
    }
  };

  const handlePayBill = async (billId: number) => {
    setBusy(true);
    try {
      await apiRequest(`/api/patient/bills/${billId}/pay`, { method: 'POST' });
      setNotice('Bill payment recorded.');
      await loadData();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Payment failed');
    } finally {
      setBusy(false);
    }
  };

  const filteredDoctors = selectedDept ? doctors.filter((d) => d.department === selectedDept) : doctors;

  const navItems: NavItem[] = [
    { id: 'overview', label: 'Overview', icon: <LayoutDashboard className="w-4 h-4" /> },
    { id: 'symptoms', label: 'Symptom Triage', icon: <Activity className="w-4 h-4" /> },
    { id: 'reports', label: 'Medical Reports (PDF)', icon: <FileText className="w-4 h-4" /> },
    { id: 'appointments', label: 'Doctors & Appointments', icon: <Calendar className="w-4 h-4" /> },
    { id: 'history', label: 'Medical History & Bills', icon: <History className="w-4 h-4" /> },
  ];

  return (
    <Layout
      user={user}
      navItems={navItems}
      activeTab={tab}
      onSelectTab={setTab}
      onLogout={onLogout}
      subtitle="Patient Portal"
    >
      {notice && (
        <div className="mb-5 p-3.5 rounded-xl bg-teal-50 border border-teal-200 text-teal-900 text-sm flex items-center justify-between">
          <span>{notice}</span>
          <button onClick={() => setNotice('')} className="text-xs font-semibold text-teal-700">Dismiss</button>
        </div>
      )}

      {tab === 'overview' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <p className="text-xs text-slate-500">Upcoming Appointments</p>
              <p className="text-2xl font-bold text-slate-900 mt-1">{summary?.upcoming_appointments ?? 0}</p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <p className="text-xs text-slate-500">RAG-Indexed PDF Reports</p>
              <p className="text-2xl font-bold text-teal-700 mt-1">{summary?.total_reports ?? 0}</p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <p className="text-xs text-slate-500">Pending Staff Confirmations</p>
              <p className="text-2xl font-bold text-amber-600 mt-1">{summary?.pending_confirmations ?? 0}</p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <p className="text-xs text-slate-500">Pending Bills</p>
              <p className="text-2xl font-bold text-slate-900 mt-1">${summary?.pending_bill_total?.toFixed(2) ?? '0.00'}</p>
            </div>
          </div>

          <div className="grid lg:grid-cols-2 gap-6">
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <h3 className="font-semibold text-slate-900 mb-3">Patient Profile</h3>
              <dl className="grid grid-cols-2 gap-3 text-sm">
                <div><dt className="text-xs text-slate-500">Blood Group</dt><dd className="font-medium">{user.patient_profile?.blood_group || 'N/A'}</dd></div>
                <div><dt className="text-xs text-slate-500">Date of Birth</dt><dd className="font-medium">{user.patient_profile?.date_of_birth || 'N/A'}</dd></div>
                <div className="col-span-2"><dt className="text-xs text-slate-500">Allergies</dt><dd className="font-medium text-rose-700">{user.patient_profile?.allergies || 'None reported'}</dd></div>
                <div className="col-span-2"><dt className="text-xs text-slate-500">Notes</dt><dd className="text-slate-700">{user.patient_profile?.medical_notes || 'No notes'}</dd></div>
              </dl>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <h3 className="font-semibold text-slate-900 mb-3">Recent Appointments</h3>
              <div className="space-y-2.5">
                {appointments.slice(0, 4).map((a) => (
                  <div key={a.id} className="p-3 rounded-lg border border-slate-200 flex items-center justify-between text-sm">
                    <div>
                      <p className="font-medium text-slate-900">{a.doctor_name} • {a.department}</p>
                      <p className="text-xs text-slate-500">{a.appointment_date} at {a.time_slot}</p>
                    </div>
                    <span className="px-2.5 py-0.5 rounded-full text-xs font-medium capitalize bg-teal-50 text-teal-800">{a.status}</span>
                  </div>
                ))}
                {appointments.length === 0 && <p className="text-sm text-slate-500">No appointments yet.</p>}
              </div>
            </div>
          </div>
        </div>
      )}

      {tab === 'symptoms' && (
        <div className="grid lg:grid-cols-5 gap-6">
          <form onSubmit={handleSymptomSubmit} className="lg:col-span-2 bg-white rounded-xl border border-slate-200 p-5 space-y-4 h-fit">
            <div>
              <h3 className="font-semibold text-slate-900">Symptom Intake & AI Department Suggestion</h3>
              <p className="text-xs text-slate-500 mt-1">
                Our multi-agent CrewAI pipeline reviews your symptoms and medical history to suggest a department for licensed staff confirmation.
              </p>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Describe Symptoms</label>
              <textarea
                required
                rows={4}
                value={symptomsText}
                onChange={(e) => setSymptomsText(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
                placeholder="e.g., Occasional chest tightness and elevated blood pressure readings over the past 3 days"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Severity</label>
                <select value={severity} onChange={(e) => setSeverity(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm">
                  <option value="mild">Mild</option>
                  <option value="moderate">Moderate</option>
                  <option value="high">High</option>
                  <option value="urgent">Urgent</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Duration</label>
                <input value={duration} onChange={(e) => setDuration(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
              </div>
            </div>
            <button disabled={busy} className="w-full py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 text-white font-semibold text-sm disabled:opacity-60">
              {busy ? 'Running Multi-Agent Triage...' : 'Get Department Suggestion'}
            </button>
          </form>

          <div className="lg:col-span-3 bg-white rounded-xl border border-slate-200 p-5 space-y-3">
            <h3 className="font-semibold text-slate-900">Department Suggestions & Staff Confirmation Status</h3>
            {symptomsList.map((s) => (
              <div key={s.id} className="rounded-xl border border-slate-200 p-4 space-y-2 bg-slate-50/50">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-sm text-slate-900">
                    Suggested: {s.confirmed_department || s.suggested_department}
                  </span>
                  <span className={`px-2.5 py-0.5 rounded-full text-xs font-medium ${
                    s.staff_confirmation_status === 'pending_staff_confirmation'
                      ? 'bg-amber-100 text-amber-800'
                      : 'bg-emerald-100 text-emerald-800'
                  }`}>
                    {s.staff_confirmation_status.replace(/_/g, ' ')}
                  </span>
                </div>
                <p className="text-xs text-slate-600"><strong>Symptoms ({s.severity}, {s.duration}):</strong> {s.symptoms}</p>
                <p className="text-xs text-slate-700 bg-white border border-slate-200 rounded-lg p-2.5 whitespace-pre-line">{s.rationale}</p>
              </div>
            ))}
            {symptomsList.length === 0 && <p className="text-sm text-slate-500">No symptom intakes submitted yet.</p>}
          </div>
        </div>
      )}

      {tab === 'reports' && (
        <div className="grid lg:grid-cols-5 gap-6">
          <form onSubmit={handleUploadReport} className="lg:col-span-2 bg-white rounded-xl border border-slate-200 p-5 space-y-4 h-fit">
            <h3 className="font-semibold text-slate-900 flex items-center gap-2">
              <Upload className="w-4 h-4 text-teal-600" /> Upload Medical Report (PDF)
            </h3>
            <p className="text-xs text-slate-500">
              Uploaded PDFs are extracted, chunked via LangChain, indexed in ChromaDB, and summarized by AI for your care team.
            </p>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Report Title</label>
              <input required value={reportTitle} onChange={(e) => setReportTitle(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" placeholder="Complete Blood Count - Dec 2026" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Report Type</label>
              <select value={reportType} onChange={(e) => setReportType(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm">
                <option>Lab Report</option>
                <option>Imaging / Radiology</option>
                <option>Cardiology / ECG</option>
                <option>Discharge Summary</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">PDF File</label>
              <input
                type="file"
                accept=".pdf,application/pdf"
                required
                onChange={(e) => setPdfFile(e.target.files?.[0] || null)}
                className="w-full text-xs text-slate-600 file:mr-3 file:py-2 file:px-3 file:rounded-lg file:border-0 file:bg-teal-50 file:text-teal-700 file:font-semibold"
              />
            </div>
            <button disabled={busy} className="w-full py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 text-white font-semibold text-sm disabled:opacity-60">
              {busy ? 'Extracting & Indexing...' : 'Upload & Run RAG Summarizer'}
            </button>
          </form>

          <div className="lg:col-span-3 space-y-3">
            {reports.map((r) => (
              <div key={r.id} className="bg-white rounded-xl border border-slate-200 p-5 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h4 className="font-semibold text-slate-900">{r.title}</h4>
                    <p className="text-xs text-slate-500">{r.report_type} • {r.file_name} • {r.chroma_chunk_count} ChromaDB chunks</p>
                  </div>
                  <button
                    onClick={() => downloadProtectedFile(`/api/patient/reports/${r.id}/download`, r.file_name)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-medium hover:bg-slate-50"
                  >
                    <Download className="w-3.5 h-3.5" /> PDF
                  </button>
                </div>
                <p className="text-xs text-slate-700 bg-slate-50 rounded-lg p-3 whitespace-pre-line">{r.ai_summary}</p>
                {r.ai_key_findings?.length > 0 && (
                  <ul className="list-disc list-inside text-xs text-slate-600 space-y-0.5">
                    {r.ai_key_findings.map((f, i) => <li key={i}>{f}</li>)}
                  </ul>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'appointments' && (
        <div className="grid lg:grid-cols-5 gap-6">
          <form onSubmit={handleBookAppointment} className="lg:col-span-2 bg-white rounded-xl border border-slate-200 p-5 space-y-4 h-fit">
            <h3 className="font-semibold text-slate-900 flex items-center gap-2">
              <Stethoscope className="w-4 h-4 text-teal-600" /> Check Availability & Book
            </h3>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Filter Department</label>
              <select
                value={selectedDept}
                onChange={(e) => {
                  const dept = e.target.value;
                  setSelectedDept(dept);
                  const match = doctors.find((d) => !dept || d.department === dept);
                  if (match) setSelectedDoctorId(match.doctor_id);
                }}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
              >
                <option value="">All Departments</option>
                {Array.from(new Set(doctors.map((d) => d.department))).map((dep) => (
                  <option key={dep} value={dep}>{dep}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Doctor</label>
              <select
                value={selectedDoctorId}
                onChange={(e) => setSelectedDoctorId(Number(e.target.value))}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
              >
                {filteredDoctors.map((d) => (
                  <option key={d.doctor_id} value={d.doctor_id}>
                    {d.full_name} ({d.department} - ${d.consultation_fee})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Preferred Date</label>
              <input type="date" value={bookingDate} onChange={(e) => setBookingDate(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1.5">Available Time Slots</label>
              <div className="grid grid-cols-4 gap-1.5 max-h-40 overflow-y-auto">
                {slots.map((s) => (
                  <button
                    key={s.time}
                    type="button"
                    disabled={!s.available}
                    onClick={() => setSelectedSlot(s.time)}
                    className={`py-1.5 rounded text-xs font-medium border ${
                      selectedSlot === s.time
                        ? 'bg-teal-600 text-white border-teal-600'
                        : s.available
                        ? 'bg-white text-slate-700 border-slate-200 hover:border-teal-400'
                        : 'bg-slate-100 text-slate-400 border-slate-200 line-through cursor-not-allowed'
                    }`}
                  >
                    {s.time}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Reason for Visit</label>
              <input value={reason} onChange={(e) => setReason(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" placeholder="Consultation reason" />
            </div>
            <button disabled={busy || !selectedSlot} className="w-full py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 text-white font-semibold text-sm disabled:opacity-60">
              {busy ? 'Booking...' : 'Book Appointment'}
            </button>
          </form>

          <div className="lg:col-span-3 bg-white rounded-xl border border-slate-200 p-5 space-y-3">
            <h3 className="font-semibold text-slate-900">Your Appointments</h3>
            {appointments.map((a) => (
              <div key={a.id} className="rounded-xl border border-slate-200 p-4 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-semibold text-sm text-slate-900">{a.doctor_name} • {a.department}</p>
                    <p className="text-xs text-slate-500">{a.appointment_date} at {a.time_slot} — {a.reason || 'Consultation'}</p>
                  </div>
                  <span className="px-2.5 py-0.5 rounded-full text-xs font-medium capitalize bg-teal-50 text-teal-800">{a.status}</span>
                </div>

                {a.status !== 'completed' && a.status !== 'cancelled' && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <button
                      onClick={() => {
                        setRescheduleId(rescheduleId === a.id ? null : a.id);
                        setRescheduleDate(a.appointment_date);
                        setRescheduleSlot(a.time_slot);
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 text-xs font-medium hover:bg-slate-50"
                    >
                      <RefreshCw className="w-3 h-3" /> Reschedule
                    </button>
                    <button
                      onClick={() => handleCancel(a.id)}
                      className="px-2.5 py-1 rounded-lg border border-rose-200 text-rose-700 text-xs font-medium hover:bg-rose-50"
                    >
                      Cancel
                    </button>
                  </div>
                )}

                {rescheduleId === a.id && (
                  <div className="flex flex-wrap items-center gap-2 bg-slate-50 p-3 rounded-lg border border-slate-200">
                    <input type="date" value={rescheduleDate} onChange={(e) => setRescheduleDate(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-xs" />
                    <input type="time" value={rescheduleSlot} onChange={(e) => setRescheduleSlot(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-xs" />
                    <button onClick={() => handleReschedule(a.id)} className="px-3 py-1.5 rounded bg-teal-600 text-white text-xs font-semibold">
                      Save New Time
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'history' && (
        <div className="grid lg:grid-cols-2 gap-6">
          <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
            <h3 className="font-semibold text-slate-900">Consultations, Prescriptions & Follow-Up Instructions</h3>
            {history.map((h) => (
              <div key={h.id} className="rounded-xl border border-slate-200 p-4 space-y-2">
                <div className="flex justify-between items-center">
                  <span className="font-semibold text-sm text-slate-900">{h.doctor_name}</span>
                  <span className="text-xs text-slate-500">{new Date(h.created_at).toLocaleDateString()}</span>
                </div>
                <p className="text-xs text-slate-700">{h.clinical_notes}</p>
                {h.prescription_items?.length > 0 && (
                  <div className="bg-emerald-50 border border-emerald-200 rounded-lg p-2.5 text-xs space-y-1">
                    <p className="font-semibold text-emerald-900">Doctor Prescription:</p>
                    {h.prescription_items.map((p, idx) => (
                      <p key={idx} className="text-emerald-800">
                        • {p.medicine} — {p.dosage}, {p.frequency} ({p.duration}) {p.instructions ? `— ${p.instructions}` : ''}
                      </p>
                    ))}
                  </div>
                )}
                {h.follow_up_instructions && (
                  <p className="text-xs text-slate-600">
                    <strong>Follow-Up:</strong> {h.follow_up_instructions} {h.follow_up_date ? `(Target: ${h.follow_up_date})` : ''}
                  </p>
                )}
              </div>
            ))}
            {history.length === 0 && <p className="text-sm text-slate-500">No consultation history yet.</p>}
          </div>

          <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
            <h3 className="font-semibold text-slate-900 flex items-center gap-2">
              <CreditCard className="w-4 h-4 text-teal-600" /> Hospital Bills
            </h3>
            {bills.map((b) => (
              <div key={b.id} className="rounded-xl border border-slate-200 p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-sm text-slate-900">{b.description}</span>
                  <span className={`px-2 py-0.5 rounded-full text-xs font-medium capitalize ${
                    b.status === 'paid' ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'
                  }`}>{b.status}</span>
                </div>
                <div className="text-xs text-slate-600 space-y-0.5">
                  {b.items?.map((it, idx) => (
                    <div key={idx} className="flex justify-between"><span>{it.label}</span><span>${Number(it.amount).toFixed(2)}</span></div>
                  ))}
                </div>
                <div className="flex items-center justify-between pt-2 border-t border-slate-100">
                  <span className="font-bold text-sm text-slate-900">Total: ${b.total_amount.toFixed(2)}</span>
                  {b.status !== 'paid' && (
                    <button onClick={() => handlePayBill(b.id)} className="px-3 py-1.5 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-xs font-semibold">
                      Pay Now
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </Layout>
  );
};
