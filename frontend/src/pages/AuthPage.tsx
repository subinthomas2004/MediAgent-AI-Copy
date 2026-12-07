import React, { useState } from 'react';
import { Activity, ShieldCheck, Stethoscope, UserCheck, UserPlus } from 'lucide-react';
import { apiRequest, saveAuth } from '../services/api';
import { User } from '../types';

interface AuthPageProps {
  onLoginSuccess: (user: User) => void;
}

const DEMO_ACCOUNTS = [
  { label: 'Patient (Aarav Sharma)', email: 'aarav.sharma@example.com', pass: 'Patient@123', role: 'Patient' },
  { label: 'Doctor (Dr. Marcus Sterling)', email: 'dr.cardio@mediagent.ai', pass: 'Doctor@123', role: 'Cardiology' },
  { label: 'Admin (Elena Vance)', email: 'admin@mediagent.ai', pass: 'Admin@123', role: 'Administrator' },
];

export const AuthPage: React.FC<AuthPageProps> = ({ onLoginSuccess }) => {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('aarav.sharma@example.com');
  const [password, setPassword] = useState('Patient@123');
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [dob, setDob] = useState('');
  const [gender, setGender] = useState('Male');
  const [bloodGroup, setBloodGroup] = useState('O+');
  const [allergies, setAllergies] = useState('None reported');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await apiRequest<{ access_token: string; user: User }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      });
      saveAuth(res.access_token, res.user);
      onLoginSuccess(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed');
    } finally {
      setLoading(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await apiRequest<{ access_token: string; user: User }>('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify({
          email,
          password,
          full_name: fullName,
          phone,
          date_of_birth: dob,
          gender,
          blood_group: bloodGroup,
          allergies,
        }),
      });
      saveAuth(res.access_token, res.user);
      onLoginSuccess(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Registration failed');
    } finally {
      setLoading(false);
    }
  };

  const quickLogin = async (demoEmail: string, demoPass: string) => {
    setEmail(demoEmail);
    setPassword(demoPass);
    setError('');
    setLoading(true);
    try {
      const res = await apiRequest<{ access_token: string; user: User }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email: demoEmail, password: demoPass }),
      });
      saveAuth(res.access_token, res.user);
      onLoginSuccess(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Demo login failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-900 via-slate-800 to-teal-950 flex items-center justify-center p-4">
      <div className="max-w-5xl w-full grid lg:grid-cols-2 bg-white rounded-2xl shadow-2xl overflow-hidden">
        {/* Left Info Panel */}
        <div className="p-8 lg:p-10 bg-gradient-to-br from-teal-700 to-slate-900 text-white flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-3 mb-6">
              <div className="w-11 h-11 rounded-xl bg-teal-400/20 border border-teal-300/30 flex items-center justify-center">
                <Activity className="w-6 h-6 text-teal-200" />
              </div>
              <div>
                <h1 className="text-2xl font-bold tracking-tight">MediAgent AI</h1>
                <p className="text-xs text-teal-200">Multi-Agent Hospital Automation Platform</p>
              </div>
            </div>

            <h2 className="text-xl font-semibold mb-3">
              Autonomous Multi-Agent Clinical & Operational Coordination
            </h2>
            <p className="text-sm text-slate-200 leading-relaxed mb-6">
              Powered by CrewAI collaborative crews, Groq LLM inference, LangChain + ChromaDB medical record RAG,
              and Gmail SMTP workflow automation with strict Human-in-the-Loop approval gates.
            </p>

            <div className="space-y-3 text-sm">
              <div className="flex items-start gap-3 bg-white/10 rounded-xl p-3">
                <UserCheck className="w-5 h-5 text-teal-300 shrink-0 mt-0.5" />
                <div>
                  <p className="font-medium">Patient Portal</p>
                  <p className="text-xs text-slate-200">Upload PDF reports, AI department triage, book/reschedule visits & bills.</p>
                </div>
              </div>
              <div className="flex items-start gap-3 bg-white/10 rounded-xl p-3">
                <Stethoscope className="w-5 h-5 text-emerald-300 shrink-0 mt-0.5" />
                <div>
                  <p className="font-medium">Doctor Workspace</p>
                  <p className="text-xs text-slate-200">RAG record Q&A, AI summaries, staff triage sign-off, manual prescriptions.</p>
                </div>
              </div>
              <div className="flex items-start gap-3 bg-white/10 rounded-xl p-3">
                <ShieldCheck className="w-5 h-5 text-cyan-300 shrink-0 mt-0.5" />
                <div>
                  <p className="font-medium">Administrator & Agent Monitor</p>
                  <p className="text-xs text-slate-200">Beds, equipment, pharmacy expiry, billing, analytics & HITL governance.</p>
                </div>
              </div>
            </div>
          </div>

          <p className="text-xs text-teal-200/80 mt-8">
            Safety Policy: Uses synthetic patient data. MediAgent AI assists hospital operations and never diagnoses diseases or prescribes medicines independently.
          </p>
        </div>

        {/* Right Form Panel */}
        <div className="p-8 lg:p-10 flex flex-col justify-center">
          <div className="flex gap-2 p-1 bg-slate-100 rounded-xl mb-6">
            <button
              type="button"
              onClick={() => { setMode('login'); setError(''); }}
              className={`flex-1 py-2 text-sm font-semibold rounded-lg transition ${
                mode === 'login' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => { setMode('register'); setError(''); setEmail(''); setPassword(''); }}
              className={`flex-1 py-2 text-sm font-semibold rounded-lg transition flex items-center justify-center gap-1.5 ${
                mode === 'register' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600'
              }`}
            >
              <UserPlus className="w-4 h-4" />
              Patient Registration
            </button>
          </div>

          {error && (
            <div className="mb-4 p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-sm">
              {error}
            </div>
          )}

          {mode === 'login' ? (
            <form onSubmit={handleLogin} className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1">Email</label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-lg border border-slate-300 focus:ring-2 focus:ring-teal-500 focus:border-teal-500 text-sm"
                  placeholder="user@mediagent.ai"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1">Password</label>
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-lg border border-slate-300 focus:ring-2 focus:ring-teal-500 focus:border-teal-500 text-sm"
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="w-full py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 text-white font-semibold text-sm shadow-sm disabled:opacity-60 transition"
              >
                {loading ? 'Signing in...' : 'Sign In to Dashboard'}
              </button>

              <div className="pt-4 border-t border-slate-200">
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2.5">
                  One-Click Synthetic Demo Accounts
                </p>
                <div className="grid gap-2">
                  {DEMO_ACCOUNTS.map((acc) => (
                    <button
                      key={acc.email}
                      type="button"
                      disabled={loading}
                      onClick={() => quickLogin(acc.email, acc.pass)}
                      className="flex items-center justify-between px-3 py-2 rounded-lg border border-slate-200 hover:border-teal-400 hover:bg-teal-50/50 text-left text-xs transition"
                    >
                      <span className="font-medium text-slate-800">{acc.label}</span>
                      <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-600 font-medium">{acc.role}</span>
                    </button>
                  ))}
                </div>
              </div>
            </form>
          ) : (
            <form onSubmit={handleRegister} className="space-y-3">
              <div className="grid sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Full Name</label>
                  <input required value={fullName} onChange={(e) => setFullName(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" placeholder="Jane Doe" />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Phone</label>
                  <input value={phone} onChange={(e) => setPhone(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" placeholder="+1-555-0199" />
                </div>
              </div>
              <div className="grid sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Email</label>
                  <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Password (min 6 chars)</label>
                  <input type="password" required minLength={6} value={password} onChange={(e) => setPassword(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
                </div>
              </div>
              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">DOB</label>
                  <input type="date" value={dob} onChange={(e) => setDob(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Gender</label>
                  <select value={gender} onChange={(e) => setGender(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm">
                    <option>Male</option>
                    <option>Female</option>
                    <option>Other</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Blood Group</label>
                  <select value={bloodGroup} onChange={(e) => setBloodGroup(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm">
                    <option>O+</option><option>O-</option><option>A+</option><option>A-</option>
                    <option>B+</option><option>B-</option><option>AB+</option><option>AB-</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Known Allergies</label>
                <input value={allergies} onChange={(e) => setAllergies(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm" />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="w-full py-2.5 rounded-lg bg-teal-600 hover:bg-teal-700 text-white font-semibold text-sm shadow-sm disabled:opacity-60"
              >
                {loading ? 'Creating Account...' : 'Register Patient Account'}
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
};
