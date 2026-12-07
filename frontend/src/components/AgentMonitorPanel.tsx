import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  Brain,
  CheckCircle2,
  Cpu,
  Database,
  Mail,
  Play,
  RefreshCw,
  ShieldAlert,
  Wrench,
  XCircle,
} from 'lucide-react';
import { apiRequest } from '../services/api';
import { AgentMemory, AgentRun, HITLApproval, UserRole } from '../types';

interface AgentOverviewData {
  system_status: {
    database_backend: string;
    groq_configured: boolean;
    groq_model: string;
    smtp_configured: boolean;
    rag_stats: {
      collection_name: string;
      indexed_chunks: number;
      embedding_backend: string;
    };
  };
  metrics: {
    total_agent_runs: number;
    groq_live_runs: number;
    pending_hitl: number;
    total_memories: number;
  };
  specialised_agents: Array<{
    name: string;
    role: string;
    capabilities: string[];
  }>;
}

export const AgentMonitorPanel: React.FC<{ role: UserRole }> = ({ role }) => {
  const [overview, setOverview] = useState<AgentOverviewData | null>(null);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [hitl, setHitl] = useState<HITLApproval[]>([]);
  const [memories, setMemories] = useState<AgentMemory[]>([]);
  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState('');

  const loadAll = async () => {
    try {
      const [ov, r, h, m] = await Promise.all([
        apiRequest<AgentOverviewData>('/api/agents/overview'),
        apiRequest<AgentRun[]>('/api/agents/runs'),
        apiRequest<HITLApproval[]>('/api/agents/hitl'),
        apiRequest<AgentMemory[]>('/api/agents/memories'),
      ]);
      setOverview(ov);
      setRuns(r);
      setHitl(h);
      setMemories(m);
    } catch (err) {
      setBanner(err instanceof Error ? err.message : 'Failed to load agent telemetry');
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const triggerWorkflow = async (workflowType: 'operations_sweep' | 'reminder_dispatch') => {
    setBusy(true);
    setBanner('');
    try {
      const res = await apiRequest<{ summary: string }>('/api/agents/trigger', {
        method: 'POST',
        body: JSON.stringify({ workflow_type: workflowType }),
      });
      setBanner(res.summary);
      await loadAll();
    } catch (err) {
      setBanner(err instanceof Error ? err.message : 'Workflow failed');
    } finally {
      setBusy(false);
    }
  };

  const handleHitlDecision = async (id: number, decision: 'approved' | 'rejected') => {
    setBusy(true);
    setBanner('');
    try {
      await apiRequest(`/api/agents/hitl/${id}/decision`, {
        method: 'POST',
        body: JSON.stringify({ decision, review_notes: `Reviewed via Agent Monitor (${decision})` }),
      });
      setBanner(`HITL #${id} marked as ${decision}.`);
      await loadAll();
    } catch (err) {
      setBanner(err instanceof Error ? err.message : 'Unable to process decision');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Telemetry Status Strip */}
      {overview && (
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          <div className="bg-white rounded-xl border border-slate-200 p-4 flex items-center gap-3">
            <div className="p-2.5 rounded-lg bg-teal-50 text-teal-700"><Database className="w-5 h-5" /></div>
            <div>
              <p className="text-xs text-slate-500">Database & Vector Store</p>
              <p className="text-sm font-semibold text-slate-900">
                {overview.system_status.database_backend === 'postgresql' ? 'PostgreSQL Live' : 'SQLite Dev Fallback'} • {overview.system_status.rag_stats.indexed_chunks} RAG Chunks
              </p>
            </div>
          </div>

          <div className="bg-white rounded-xl border border-slate-200 p-4 flex items-center gap-3">
            <div className="p-2.5 rounded-lg bg-indigo-50 text-indigo-700"><Cpu className="w-5 h-5" /></div>
            <div>
              <p className="text-xs text-slate-500">CrewAI + Groq LLM</p>
              <p className="text-sm font-semibold text-slate-900">
                {overview.system_status.groq_configured ? `Live (${overview.system_status.groq_model})` : 'Fallback Mode (Set GROQ_API_KEY)'}
              </p>
            </div>
          </div>

          <div className="bg-white rounded-xl border border-slate-200 p-4 flex items-center gap-3">
            <div className="p-2.5 rounded-lg bg-amber-50 text-amber-700"><ShieldAlert className="w-5 h-5" /></div>
            <div>
              <p className="text-xs text-slate-500">Pending HITL Approvals</p>
              <p className="text-sm font-semibold text-slate-900">{overview.metrics.pending_hitl} awaiting sign-off</p>
            </div>
          </div>

          <div className="bg-white rounded-xl border border-slate-200 p-4 flex items-center gap-3">
            <div className="p-2.5 rounded-lg bg-emerald-50 text-emerald-700"><Mail className="w-5 h-5" /></div>
            <div>
              <p className="text-xs text-slate-500">Gmail SMTP Automation</p>
              <p className="text-sm font-semibold text-slate-900">
                {overview.system_status.smtp_configured ? 'SMTP Connected' : 'Audit Log Mode (Set SMTP env)'}
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Action Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white rounded-xl border border-slate-200 p-4">
        <div>
          <h3 className="font-semibold text-slate-900 flex items-center gap-2">
            <Bot className="w-5 h-5 text-teal-600" />
            Autonomous Multi-Agent Control Center
          </h3>
          <p className="text-xs text-slate-500">
            Trigger collaborative CrewAI workflows with autonomous planning, tool calling, persistent memory, and self-reflection.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={loadAll}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
          {role === 'admin' && (
            <>
              <button
                disabled={busy}
                onClick={() => triggerWorkflow('reminder_dispatch')}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-700 text-white text-xs font-semibold disabled:opacity-60"
              >
                <Mail className="w-3.5 h-3.5" /> Dispatch Appointment Reminders
              </button>
              <button
                disabled={busy}
                onClick={() => triggerWorkflow('operations_sweep')}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-xs font-semibold disabled:opacity-60"
              >
                <Play className="w-3.5 h-3.5" /> Run Autonomous Operations Sweep
              </button>
            </>
          )}
        </div>
      </div>

      {banner && (
        <div className="p-3.5 rounded-xl bg-teal-50 border border-teal-200 text-teal-900 text-sm">
          {banner}
        </div>
      )}

      {/* Specialised Agents Roster */}
      {overview && (
        <div className="bg-white rounded-xl border border-slate-200 p-5">
          <h4 className="font-semibold text-slate-900 mb-3">Specialised Collaborating CrewAI Agents</h4>
          <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-3">
            {overview.specialised_agents.map((ag) => (
              <div key={ag.name} className="rounded-lg border border-slate-200 p-3.5 bg-slate-50/70">
                <p className="font-semibold text-sm text-slate-900">{ag.name}</p>
                <p className="text-xs text-slate-600 mt-1">{ag.role}</p>
                <div className="flex flex-wrap gap-1.5 mt-2.5">
                  {ag.capabilities.map((cap) => (
                    <span key={cap} className="px-2 py-0.5 text-[11px] rounded-full bg-teal-100 text-teal-800 font-medium">
                      {cap}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Human-in-the-Loop (HITL) Approval Queue */}
      <div className="bg-white rounded-xl border border-slate-200 p-5">
        <div className="flex items-center justify-between mb-3">
          <h4 className="font-semibold text-slate-900 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-600" />
            Human-in-the-Loop (HITL) Approval Queue
          </h4>
          <span className="text-xs text-slate-500">{hitl.filter((h) => h.status === 'pending').length} pending</span>
        </div>
        <div className="space-y-3">
          {hitl.map((item) => {
            const canDecide =
              item.status === 'pending' &&
              (role === 'admin' || item.action_type === 'department_confirmation');
            return (
              <div key={item.id} className="rounded-lg border border-slate-200 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-semibold text-sm text-slate-900">{item.title}</span>
                    <span className={`px-2 py-0.5 text-[11px] rounded-full font-medium capitalize ${
                      item.status === 'pending'
                        ? 'bg-amber-100 text-amber-800'
                        : item.status === 'approved'
                        ? 'bg-emerald-100 text-emerald-800'
                        : 'bg-rose-100 text-rose-800'
                    }`}>
                      {item.status}
                    </span>
                    <span className="px-2 py-0.5 text-[11px] rounded-full bg-slate-100 text-slate-700">
                      Risk: {item.risk_level}
                    </span>
                  </div>
                  <p className="text-xs text-slate-600 mt-1">{item.summary}</p>
                </div>
                {canDecide && (
                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      disabled={busy}
                      onClick={() => handleHitlDecision(item.id, 'approved')}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Approve
                    </button>
                    <button
                      disabled={busy}
                      onClick={() => handleHitlDecision(item.id, 'rejected')}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold"
                    >
                      <XCircle className="w-3.5 h-3.5" /> Reject
                    </button>
                  </div>
                )}
              </div>
            );
          })}
          {hitl.length === 0 && <p className="text-sm text-slate-500">No HITL items recorded yet.</p>}
        </div>
      </div>

      {/* CrewAI Workflow Execution Traces & Persistent Memory */}
      <div className="grid lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <h4 className="font-semibold text-slate-900">Agent Workflow Traces (Planning, Delegation, Tool Calls & Self-Reflection)</h4>
          <div className="space-y-3 max-h-[540px] overflow-y-auto pr-1">
            {runs.map((run) => (
              <div key={run.id} className="rounded-xl border border-slate-200 p-4 space-y-2.5 bg-slate-50/50">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-sm text-slate-900">{run.workflow_name}</span>
                  <div className="flex items-center gap-1.5 text-[11px]">
                    <span className="px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-800 font-medium">{run.llm_mode}</span>
                    <span className="px-2 py-0.5 rounded-full bg-slate-200 text-slate-700">{run.duration_ms} ms</span>
                    <span className="px-2 py-0.5 rounded-full bg-teal-100 text-teal-800 font-medium">{run.status}</span>
                  </div>
                </div>

                {run.plan_steps?.length > 0 && (
                  <div className="text-xs text-slate-700">
                    <p className="font-semibold text-slate-800 mb-1">Autonomous Plan:</p>
                    <ul className="list-disc list-inside space-y-0.5">
                      {run.plan_steps.map((st, idx) => <li key={idx}>{st}</li>)}
                    </ul>
                  </div>
                )}

                {run.delegation_trace?.length > 0 && (
                  <div className="text-xs">
                    <p className="font-semibold text-slate-800 mb-1">Agent Delegation Chain:</p>
                    <div className="flex flex-wrap gap-1.5">
                      {run.delegation_trace.map((d, idx) => (
                        <span key={idx} className="px-2 py-1 rounded bg-white border border-slate-200 text-slate-700">
                          {d.from} → {d.to}: <strong>{d.task}</strong>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {run.tool_calls?.length > 0 && (
                  <div className="text-xs flex flex-wrap items-center gap-1.5">
                    <Wrench className="w-3.5 h-3.5 text-slate-500" />
                    {run.tool_calls.map((tc, idx) => (
                      <code key={idx} className="px-2 py-0.5 rounded bg-slate-200/80 text-slate-800">
                        {String(tc.tool || 'tool')}
                      </code>
                    ))}
                  </div>
                )}

                <div className="text-xs rounded-lg bg-emerald-50 border border-emerald-200 p-2.5 text-emerald-900">
                  <strong>Self-Reflection Critique:</strong> {run.reflection_notes}
                </div>

                <p className="text-xs text-slate-700 bg-white border border-slate-200 rounded-lg p-2.5 whitespace-pre-line">
                  {run.final_output}
                </p>
              </div>
            ))}
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
          <h4 className="font-semibold text-slate-900 flex items-center gap-2">
            <Brain className="w-4 h-4 text-purple-600" />
            Persistent Agent Memory
          </h4>
          <div className="space-y-2.5 max-h-[540px] overflow-y-auto pr-1">
            {memories.map((m) => (
              <div key={m.id} className="rounded-lg border border-slate-200 p-3 bg-slate-50/70">
                <div className="flex items-center justify-between text-[11px] text-slate-500 mb-1">
                  <span className="font-semibold text-purple-700">{m.agent_name}</span>
                  <span className="uppercase">{m.scope}</span>
                </div>
                <p className="text-xs font-mono text-slate-700 mb-1">{m.memory_key}</p>
                <p className="text-xs text-slate-600">{m.content}</p>
              </div>
            ))}
            {memories.length === 0 && <p className="text-sm text-slate-500">No persistent memories stored yet.</p>}
          </div>
        </div>
      </div>
    </div>
  );
};
