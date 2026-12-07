from datetime import date, datetime
from typing import Any, List, Optional
from pydantic import BaseModel, EmailStr, Field


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict[str, Any]


class RegisterPatientRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6)
    full_name: str = Field(min_length=2)
    phone: str = ""
    date_of_birth: str = ""
    gender: str = ""
    blood_group: str = ""
    allergies: str = "None reported"
    emergency_contact: str = ""
    address: str = ""


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class SymptomInputRequest(BaseModel):
    symptoms: str = Field(min_length=3)
    severity: str = "moderate"
    duration: str = "2 days"


class AppointmentCreateRequest(BaseModel):
    doctor_id: int
    appointment_date: date
    time_slot: str
    reason: str = ""
    department: Optional[str] = None


class AppointmentRescheduleRequest(BaseModel):
    appointment_date: date
    time_slot: str
    reason: Optional[str] = None


class AppointmentStatusRequest(BaseModel):
    status: str
    notes: Optional[str] = None


class PrescriptionItemSchema(BaseModel):
    medicine: str
    dosage: str
    frequency: str
    duration: str
    instructions: str = ""


class ConsultationCreateRequest(BaseModel):
    appointment_id: Optional[int] = None
    patient_id: int
    clinical_notes: str = Field(min_length=3)
    prescription_items: List[PrescriptionItemSchema] = Field(default_factory=list)
    follow_up_instructions: str = ""
    follow_up_date: Optional[date] = None
    send_follow_up_email: bool = True


class ConfirmDepartmentRequest(BaseModel):
    confirmed_department: str
    status: str = "confirmed"  # confirmed | reassigned
    notes: str = ""


class BedCreateOrUpdateRequest(BaseModel):
    bed_number: str
    ward: str
    department: str
    bed_type: str = "General"
    status: str = "available"
    patient_id: Optional[int] = None
    notes: str = ""


class BedAssignRequest(BaseModel):
    status: str
    patient_id: Optional[int] = None
    notes: str = ""


class EquipmentRequest(BaseModel):
    name: str
    asset_tag: str
    category: str
    department: str
    status: str = "operational"
    last_maintenance_date: Optional[date] = None
    next_maintenance_date: Optional[date] = None
    notes: str = ""


class EquipmentStatusRequest(BaseModel):
    status: str
    next_maintenance_date: Optional[date] = None
    notes: Optional[str] = None


class PharmacyItemRequest(BaseModel):
    name: str
    generic_name: str = ""
    category: str = "General"
    batch_number: str
    stock_quantity: int = 0
    reorder_threshold: int = 25
    unit: str = "units"
    unit_price: float = 10.0
    expiry_date: date
    supplier: str = ""


class PharmacyStockAdjustRequest(BaseModel):
    stock_quantity: int
    reorder_threshold: Optional[int] = None


class BillCreateRequest(BaseModel):
    patient_id: int
    appointment_id: Optional[int] = None
    description: str
    items: List[dict[str, Any]]
    status: str = "pending"


class ExpenseCreateRequest(BaseModel):
    title: str
    category: str
    amount: float
    vendor: str = ""
    expense_date: Optional[date] = None
    notes: str = ""


class HITLDecisionRequest(BaseModel):
    decision: str  # approved | rejected
    review_notes: str = ""
    override_value: Optional[str] = None


class RagQueryRequest(BaseModel):
    patient_id: int
    question: str = Field(min_length=3)


class WorkflowTriggerRequest(BaseModel):
    workflow_type: str = "operations_sweep"  # operations_sweep | reminder_dispatch | inventory_procurement
    notes: str = ""
