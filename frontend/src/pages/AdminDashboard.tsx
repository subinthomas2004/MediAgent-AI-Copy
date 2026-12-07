import React, { useEffect, useState } from 'react';
import {
  BarChart3,
  BedDouble,
  Bot,
  CreditCard,
  Mail,
  Package,
  Pill,
  Wrench,
} from 'lucide-react';
import { AgentMonitorPanel } from '../components/AgentMonitorPanel';
import { Layout, NavItem } from '../components/Layout';
import { apiRequest } from '../services/api';
import { Bill, User } from '../types';

interface BedRow {
  id: number;
  bed_number: string;
  ward: string;
  department: string;
  bed_type: string;
  status: string;
  patient_id?: number | null;
  patient_name?: string | null;
}

interface EquipmentRow {
  id: number;
  name: string;
  asset_tag: string;
  category: string;
  department: string;
  status: string;
  next_maintenance_date?: string | null;
  notes: string;
}

interface PharmacyRow {
  id: number;
  name: string;
  generic_name: string;
  category: string;
  batch_number: string;
  stock_quantity: number;
  reorder_threshold: number;
  unit: string;
  unit_price: number;
  expiry_date: string;
  days_to_expiry: number;
  is_low_stock: boolean;
  is_expiring_soon: boolean;
  supplier: string;
}

interface PurchaseReqRow {
  id: number;
  item_name: string;
  requested_quantity: number;
  estimated_cost: number;
  supplier: string;
  reason: string;
  status: string;
  requested_by_agent: string;
}

interface ExpenseRow {
  id: number;
  title: string;
  category: string;
  amount: number;
  vendor: string;
  expense_date: string;
}

interface EmailLogRow {
  id: number;
  recipient_email: string;
  subject: string;
  email_type: string;
  status: string;
  created_at: string;
}

interface AnalyticsData {
  beds: { total: number; occupied: number; available: number; maintenance: number; occupancy_pct: number };
  equipment: { total: number; operational: number; needs_attention: number };
  pharmacy: { total_items: number; low_stock_count: number; expiring_soon_count: number };
  financials: {
    collected_revenue: number;
    pending_receivables: number;
    total_expenses: number;
    net_balance: number;
    expenses_by_category: Record<string, number>;
  };
  appointments: { total: number; by_department: Record<string, number> };
  agents: { total_runs: number; pending_hitl: number; emails_logged: number };
}

export const AdminDashboard: React.FC<{ user: User; onLogout: () => void }> = ({ user, onLogout }) => {
  const [tab, setTab] = useState('analytics');
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [beds, setBeds] = useState<BedRow[]>([]);
  const [equipment, setEquipment] = useState<EquipmentRow[]>([]);
  const [pharmacy, setPharmacy] = useState<PharmacyRow[]>([]);
  const [purchaseReqs, setPurchaseReqs] = useState<PurchaseReqRow[]>([]);
  const [bills, setBills] = useState<Bill[]>([]);
  const [expenses, setExpenses] = useState<ExpenseRow[]>([]);
  const [emails, setEmails] = useState<EmailLogRow[]>([]);
  const [patients, setPatients] = useState<User[]>([]);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  // Forms
  const [newBedNum, setNewBedNum] = useState('');
  const [newBedWard, setNewBedWard] = useState('North General');
  const [newBedDept, setNewBedDept] = useState('General Medicine');
  const [assignPatientMap, setAssignPatientMap] = useState<Record<number, number>>({});

  const [newMedName, setNewMedName] = useState('');
  const [newMedBatch, setNewMedBatch] = useState('');
  const [newMedQty, setNewMedQty] = useState(50);
  const [newMedExpiry, setNewMedExpiry] = useState('2027-06-30');
  const [newMedSupplier, setNewMedSupplier] = useState('MedSupply Corp');

  const [expTitle, setExpTitle] = useState('');
  const [expCat, setExpCat] = useState('utilities');
  const [expAmount, setExpAmount] = useState(250);
  const [expVendor, setExpVendor] = useState('');

  const loadAll = async () => {
    try {
      const [an, bd, eq, ph, pr, bl, ex, em, pt] = await Promise.all([
        apiRequest<AnalyticsData>('/api/admin/analytics'),
        apiRequest<BedRow[]>('/api/admin/beds'),
        apiRequest<EquipmentRow[]>('/api/admin/equipment'),
        apiRequest<PharmacyRow[]>('/api/admin/pharmacy'),
        apiRequest<PurchaseReqRow[]>('/api/admin/purchase-requests'),
        apiRequest<Bill[]>('/api/admin/bills'),
        apiRequest<ExpenseRow[]>('/api/admin/expenses'),
        apiRequest<EmailLogRow[]>('/api/admin/emails'),
        apiRequest<User[]>('/api/doctor/patients'),
      ]);
      setAnalytics(an);
      setBeds(bd);
      setEquipment(eq);
      setPharmacy(ph);
      setPurchaseReqs(pr);
      setBills(bl);
      setExpenses(ex);
      setEmails(em);
      setPatients(pt);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Failed to load admin data');
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const updateBed = async (bedId: number, status: string, patientId?: number | null) => {
    setBusy(true);
    try {
      await apiRequest(`/api/admin/beds/${bedId}`, {
        method: 'PATCH',
        body: JSON.stringify({ status, patient_id: patientId || null }),
      });
      await loadAll();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Bed update failed');
    } finally {
      setBusy(false);
    }
  };

  const addBed = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await apiRequest('/api/admin/beds', {
        method: 'POST',
        body: JSON.stringify({ bed_number: newBedNum, ward: newBedWard, department: newBedDept, bed_type: 'General' }),
      });
      setNewBedNum('');
      await loadAll();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Failed to add bed');
    } finally {
      setBusy(false);
    }
  };

  const toggleEquipment = async (eq: EquipmentRow, nextStatus: string) => {
    setBusy(true);
    try {
      await apiRequest(`/api/admin/equipment/${eq.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: nextStatus }),
      });
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  const adjustStock = async (item: PharmacyRow, delta: number) => {
    setBusy(true);
    try {
      await apiRequest(`/api/admin/pharmacy/${item.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ stock_quantity: Math.max(0, item.stock_quantity + delta) }),
      });
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  const addMedicine = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await apiRequest('/api/admin/pharmacy', {
        method: 'POST',
        body: JSON.stringify({
          name: newMedName,
          batch_number: newMedBatch,
          stock_quantity: Number(newMedQty),
          reorder_threshold: 25,
          expiry_date: newMedExpiry,
          supplier: newMedSupplier,
          unit: 'boxes',
          unit_price: 15.0,
        }),
      });
      setNewMedName('');
      setNewMedBatch('');
      await loadAll();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Failed to add medicine');
    } finally {
      setBusy(false);
    }
  };

  const reviewPurchase = async (prId: number, decision: 'approved' | 'rejected') => {
    setBusy(true);
    try {
      await apiRequest(`/api/admin/purchase-requests/${prId}/review`, {
        method: 'POST',
        body: JSON.stringify({ decision, review_notes: `Admin ${decision}` }),
      });
      setNotice(`Purchase Request #${prId} ${decision}.`);
      await loadAll();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Review failed');
    } finally {
      setBusy(false);
    }
  };

  const markPaid = async (billId: number) => {
    setBusy(true);
    try {
      await apiRequest(`/api/admin/bills/${billId}/mark-paid`, { method: 'PATCH' });
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  const addExpense = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await apiRequest('/api/admin/expenses', {
        method: 'POST',
        body: JSON.stringify({ title: expTitle, category: expCat, amount: Number(expAmount), vendor: expVendor }),
      });
      setExpTitle('');
      setExpVendor('');
      await loadAll();
    } finally {
      setBusy(false);
    }
  };

  const pendingPrs = purchaseReqs.filter((p) => p.status === 'pending_approval').length;

  const navItems: NavItem[] = [
    { id: 'analytics', label: 'Hospital Analytics', icon: <BarChart3 className="w-4 h-4" /> },
    { id: 'resources', label: 'Beds & Equipment', icon: <BedDouble className="w-4 h-4" /> },
    { id: 'pharmacy', label: 'Pharmacy & Purchase Reqs', icon: <Pill className="w-4 h-4" />, badge: pendingPrs },
    { id: 'finance', label: 'Billing, Expenses & Email', icon: <CreditCard className="w-4 h-4" /> },
    { id: 'agents', label: 'AI Agent Monitor & HITL', icon: <Bot className="w-4 h-4" />, badge: analytics?.agents.pending_hitl },
  ];

  return (
    <Layout
      user={user}
      navItems={navItems}
      activeTab={tab}
      onSelectTab={setTab}
      onLogout={onLogout}
      subtitle="Hospital Administration"
    >
      {notice && (
        <div className="mb-5 p-3.5 rounded-xl bg-indigo-50 border border-indigo-200 text-indigo-900 text-sm flex justify-between">
          <span>{notice}</span>
          <button onClick={() => setNotice('')} className="text-xs font-semibold">Dismiss</button>
        </div>
      )}

      {tab === 'analytics' && analytics && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <p className="text-xs text-slate-500">Bed Occupancy</p>
              <p className="text-2xl font-bold text-slate-900 mt-1">{analytics.beds.occupancy_pct}%</p>
              <p className="text-xs text-slate-500 mt-1">{analytics.beds.occupied}/{analytics.beds.total} occupied • {analytics.beds.available} free</p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <p className="text-xs text-slate-500">Collected Revenue vs Expenses</p>
              <p className="text-2xl font-bold text-emerald-700 mt-1">${analytics.financials.collected_revenue.toFixed(0)}</p>
              <p className="text-xs text-slate-500 mt-1">Expenses: ${analytics.financials.total_expenses.toFixed(0)} • Pending: ${analytics.financials.pending_receivables.toFixed(0)}</p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <p className="text-xs text-slate-500">Pharmacy & Equipment Alerts</p>
              <p className="text-2xl font-bold text-amber-600 mt-1">
                {analytics.pharmacy.low_stock_count + analytics.pharmacy.expiring_soon_count + analytics.equipment.needs_attention}
              </p>
              <p className="text-xs text-slate-500 mt-1">
                {analytics.pharmacy.low_stock_count} low stock • {analytics.pharmacy.expiring_soon_count} expiring • {analytics.equipment.needs_attention} equip
              </p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-5">
              <p className="text-xs text-slate-500">AI Automation Runs</p>
              <p className="text-2xl font-bold text-indigo-700 mt-1">{analytics.agents.total_runs}</p>
              <p className="text-xs text-slate-500 mt-1">{analytics.agents.pending_hitl} pending HITL • {analytics.agents.emails_logged} emails</p>
            </div>
          </div>

          <div className="grid lg:grid-cols-2 gap-6">
            <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
              <h3 className="font-semibold text-slate-900">Appointments by Department</h3>
              {Object.entries(analytics.appointments.by_department).map(([dept, count]) => (
                <div key={dept} className="space-y-1">
                  <div className="flex justify-between text-xs font-medium text-slate-700">
                    <span>{dept}</span><span>{count}</span>
                  </div>
                  <div className="w-full h-2.5 rounded-full bg-slate-100 overflow-hidden">
                    <div
                      className="h-full bg-teal-600 rounded-full"
                      style={{ width: `${Math.min(100, (count / Math.max(1, analytics.appointments.total)) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
              <h3 className="font-semibold text-slate-900">Hospital Expenses by Category</h3>
              {Object.entries(analytics.financials.expenses_by_category).map(([cat, amt]) => (
                <div key={cat} className="space-y-1">
                  <div className="flex justify-between text-xs font-medium text-slate-700 capitalize">
                    <span>{cat}</span><span>${amt.toFixed(2)}</span>
                  </div>
                  <div className="w-full h-2.5 rounded-full bg-slate-100 overflow-hidden">
                    <div
                      className="h-full bg-indigo-600 rounded-full"
                      style={{ width: `${Math.min(100, (amt / Math.max(1, analytics.financials.total_expenses)) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {tab === 'resources' && (
        <div className="space-y-6">
          <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className="font-semibold text-slate-900 flex items-center gap-2"><BedDouble className="w-4 h-4 text-teal-600" /> Hospital Bed Management</h3>
              <form onSubmit={addBed} className="flex flex-wrap gap-2">
                <input required placeholder="Bed # (e.g. ICU-103)" value={newBedNum} onChange={(e) => setNewBedNum(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-xs" />
                <input value={newBedWard} onChange={(e) => setNewBedWard(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-xs" />
                <input value={newBedDept} onChange={(e) => setNewBedDept(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-xs" />
                <button disabled={busy} className="px-3 py-1.5 rounded bg-teal-600 text-white text-xs font-semibold">Add Bed</button>
              </form>
            </div>
            <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {beds.map((b) => (
                <div key={b.id} className="rounded-xl border border-slate-200 p-3.5 space-y-2 bg-slate-50/50">
                  <div className="flex justify-between items-center">
                    <span className="font-semibold text-sm text-slate-900">{b.bed_number} • {b.bed_type}</span>
                    <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium capitalize ${
                      b.status === 'available' ? 'bg-emerald-100 text-emerald-800' : b.status === 'occupied' ? 'bg-amber-100 text-amber-800' : 'bg-slate-200 text-slate-700'
                    }`}>{b.status}</span>
                  </div>
                  <p className="text-xs text-slate-500">{b.ward} ({b.department})</p>
                  {b.patient_name && <p className="text-xs font-medium text-slate-800">Patient: {b.patient_name}</p>}
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {b.status === 'available' && patients.length > 0 && (
                      <>
                        <select
                          value={assignPatientMap[b.id] || patients[0].id}
                          onChange={(e) => setAssignPatientMap({ ...assignPatientMap, [b.id]: Number(e.target.value) })}
                          className="px-2 py-1 rounded border border-slate-300 text-xs flex-1"
                        >
                          {patients.map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
                        </select>
                        <button
                          onClick={() => updateBed(b.id, 'occupied', assignPatientMap[b.id] || patients[0].id)}
                          className="px-2.5 py-1 rounded bg-teal-600 text-white text-xs font-semibold"
                        >Admit</button>
                      </>
                    )}
                    {b.status !== 'available' && (
                      <button onClick={() => updateBed(b.id, 'available')} className="px-2.5 py-1 rounded bg-emerald-600 text-white text-xs font-semibold">
                        Mark Available
                      </button>
                    )}
                    {b.status === 'available' && (
                      <button onClick={() => updateBed(b.id, 'maintenance')} className="px-2.5 py-1 rounded border border-slate-300 text-xs">
                        Maintenance
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
            <h3 className="font-semibold text-slate-900 flex items-center gap-2"><Wrench className="w-4 h-4 text-teal-600" /> Medical Equipment Tracking</h3>
            <div className="grid sm:grid-cols-2 gap-3">
              {equipment.map((eq) => (
                <div key={eq.id} className="rounded-xl border border-slate-200 p-3.5 flex items-center justify-between gap-3">
                  <div>
                    <p className="font-semibold text-sm text-slate-900">{eq.name} ({eq.asset_tag})</p>
                    <p className="text-xs text-slate-500">{eq.department} • {eq.category} • Next Maint: {eq.next_maintenance_date || 'N/A'}</p>
                  </div>
                  <select
                    value={eq.status}
                    onChange={(e) => toggleEquipment(eq, e.target.value)}
                    className="px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs font-medium"
                  >
                    <option value="operational">operational</option>
                    <option value="in_use">in_use</option>
                    <option value="maintenance">maintenance</option>
                    <option value="out_of_service">out_of_service</option>
                  </select>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {tab === 'pharmacy' && (
        <div className="space-y-6">
          <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className="font-semibold text-slate-900">Pharmacy Inventory & Expiry Alerts</h3>
              <form onSubmit={addMedicine} className="flex flex-wrap gap-2">
                <input required placeholder="Medicine Name" value={newMedName} onChange={(e) => setNewMedName(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-xs" />
                <input required placeholder="Batch #" value={newMedBatch} onChange={(e) => setNewMedBatch(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-xs w-28" />
                <input type="number" value={newMedQty} onChange={(e) => setNewMedQty(Number(e.target.value))} className="px-2.5 py-1.5 rounded border border-slate-300 text-xs w-20" />
                <input type="date" value={newMedExpiry} onChange={(e) => setNewMedExpiry(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-xs" />
                <button disabled={busy} className="px-3 py-1.5 rounded bg-teal-600 text-white text-xs font-semibold">Add Medicine</button>
              </form>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Medicine</th>
                    <th className="py-2 pr-3">Batch</th>
                    <th className="py-2 pr-3">Stock</th>
                    <th className="py-2 pr-3">Expiry</th>
                    <th className="py-2 pr-3">Alerts</th>
                    <th className="py-2">Adjust</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {pharmacy.map((p) => (
                    <tr key={p.id}>
                      <td className="py-2.5 pr-3 font-medium text-slate-900">{p.name}</td>
                      <td className="py-2.5 pr-3 text-slate-600">{p.batch_number}</td>
                      <td className="py-2.5 pr-3">{p.stock_quantity} {p.unit} (min {p.reorder_threshold})</td>
                      <td className="py-2.5 pr-3">{p.expiry_date} ({p.days_to_expiry}d)</td>
                      <td className="py-2.5 pr-3 space-x-1">
                        {p.is_low_stock && <span className="px-2 py-0.5 rounded-full bg-rose-100 text-rose-800 font-medium">Low Stock</span>}
                        {p.is_expiring_soon && <span className="px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 font-medium">{p.days_to_expiry < 0 ? 'Expired' : 'Expiring Soon'}</span>}
                      </td>
                      <td className="py-2.5 space-x-1">
                        <button onClick={() => adjustStock(p, -5)} className="px-2 py-1 rounded border border-slate-200">-5</button>
                        <button onClick={() => adjustStock(p, 25)} className="px-2 py-1 rounded border border-slate-200">+25</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
            <h3 className="font-semibold text-slate-900 flex items-center gap-2"><Package className="w-4 h-4 text-indigo-600" /> AI-Drafted Purchase Requests</h3>
            {purchaseReqs.map((pr) => (
              <div key={pr.id} className="rounded-xl border border-slate-200 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <p className="font-semibold text-sm text-slate-900">{pr.item_name} — {pr.requested_quantity} units (${pr.estimated_cost.toFixed(2)})</p>
                  <p className="text-xs text-slate-600">{pr.reason} • Supplier: {pr.supplier} • By: {pr.requested_by_agent}</p>
                </div>
                <div className="flex items-center gap-2">
                  <span className={`px-2.5 py-0.5 rounded-full text-xs font-medium capitalize ${
                    pr.status === 'pending_approval' ? 'bg-amber-100 text-amber-800' : pr.status === 'approved' ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-800'
                  }`}>{pr.status.replace('_', ' ')}</span>
                  {pr.status === 'pending_approval' && (
                    <>
                      <button disabled={busy} onClick={() => reviewPurchase(pr.id, 'approved')} className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold">Approve</button>
                      <button disabled={busy} onClick={() => reviewPurchase(pr.id, 'rejected')} className="px-3 py-1.5 rounded-lg bg-rose-600 text-white text-xs font-semibold">Reject</button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'finance' && (
        <div className="space-y-6">
          <div className="grid lg:grid-cols-2 gap-6">
            <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
              <h3 className="font-semibold text-slate-900">Patient Billing Ledger</h3>
              {bills.map((b) => (
                <div key={b.id} className="rounded-lg border border-slate-200 p-3 flex items-center justify-between text-xs">
                  <div>
                    <p className="font-semibold text-slate-900">{b.patient_name} — {b.description}</p>
                    <p className="text-slate-500">${b.total_amount.toFixed(2)} • {b.status}</p>
                  </div>
                  {b.status !== 'paid' && (
                    <button onClick={() => markPaid(b.id)} className="px-3 py-1.5 rounded bg-teal-600 text-white font-semibold">Mark Paid</button>
                  )}
                </div>
              ))}
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
              <h3 className="font-semibold text-slate-900">Hospital Expenses</h3>
              <form onSubmit={addExpense} className="grid grid-cols-2 gap-2">
                <input required placeholder="Expense title" value={expTitle} onChange={(e) => setExpTitle(e.target.value)} className="col-span-2 px-2.5 py-1.5 rounded border border-slate-300 text-xs" />
                <select value={expCat} onChange={(e) => setExpCat(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-xs">
                  <option value="utilities">utilities</option><option value="equipment">equipment</option><option value="pharmacy">pharmacy</option><option value="staffing">staffing</option>
                </select>
                <input type="number" required value={expAmount} onChange={(e) => setExpAmount(Number(e.target.value))} className="px-2.5 py-1.5 rounded border border-slate-300 text-xs" />
                <input placeholder="Vendor" value={expVendor} onChange={(e) => setExpVendor(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-xs" />
                <button disabled={busy} className="px-3 py-1.5 rounded bg-indigo-600 text-white text-xs font-semibold">Record Expense</button>
              </form>
              <div className="space-y-2 max-h-60 overflow-y-auto">
                {expenses.map((ex) => (
                  <div key={ex.id} className="rounded-lg border border-slate-200 p-2.5 flex justify-between text-xs">
                    <div><p className="font-medium text-slate-900">{ex.title}</p><p className="text-slate-500 capitalize">{ex.category} • {ex.vendor} • {ex.expense_date}</p></div>
                    <span className="font-bold text-slate-800">${ex.amount.toFixed(2)}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
            <h3 className="font-semibold text-slate-900 flex items-center gap-2"><Mail className="w-4 h-4 text-teal-600" /> Automated Gmail SMTP Email Audit Log</h3>
            <div className="space-y-2 max-h-72 overflow-y-auto">
              {emails.map((em) => (
                <div key={em.id} className="rounded-lg border border-slate-200 p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div>
                    <p className="font-semibold text-slate-900">{em.subject}</p>
                    <p className="text-slate-500">To: {em.recipient_email} • Type: {em.email_type}</p>
                  </div>
                  <span className={`px-2 py-0.5 rounded-full font-medium ${
                    em.status === 'sent' ? 'bg-emerald-100 text-emerald-800' : em.status === 'simulated' ? 'bg-sky-100 text-sky-800' : 'bg-rose-100 text-rose-800'
                  }`}>{em.status}</span>
                </div>
              ))}
              {emails.length === 0 && <p className="text-xs text-slate-500">No automated emails dispatched yet.</p>}
            </div>
          </div>
        </div>
      )}

      {tab === 'agents' && <AgentMonitorPanel role="admin" />}
    </Layout>
  );
};
