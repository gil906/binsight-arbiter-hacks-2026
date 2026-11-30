"""Pydantic data models for BinSight waste triage and municipal diversion analytics."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class BinStream(str, Enum):
    RECYCLE = "recycle"
    COMPOST = "compost"
    TRASH = "trash"
    HAZMAT = "hazmat"
    SPLIT = "split"


class RiskLevel(str, Enum):
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    CRITICAL = "critical"


class MunicipalityRulebook(BaseModel):
    id: str
    name: str
    region: str
    agency: str
    zip_prefixes: list[str] = Field(default_factory=list)
    stream_type: str = Field(
        default="single_stream",
        description="single_stream or dual_stream",
    )
    accepts_curbside_compost: bool = True
    accepts_pla_in_compost: bool = False
    accepts_soiled_paper_in_compost: bool = True
    accepts_glass_curbside: bool = True
    accepts_cartons_recycle: bool = True
    accepts_clean_foil_recycle: bool = True
    requires_cap_on_bottles: bool = True
    mrf_contamination_fee_per_ton: float = Field(
        default=145.0,
        ge=0.0,
        description="MRF contamination surcharge/rejection cost in USD per short ton",
    )
    landfill_tipping_fee_per_ton: float = Field(
        default=120.0,
        ge=0.0,
        description="Landfill tipping fee in USD per short ton",
    )
    baseline_contamination_rate: float = Field(
        default=0.25,
        ge=0.0,
        le=1.0,
        description="Baseline residential recycling contamination rate (e.g. 0.25 = 25%)",
    )
    hazmat_dropoff_note: str = (
        "Drop off at a certified Call2Recycle or Household Hazardous Waste (HHW) facility."
    )
    rulebook_version: str = "2026.1"
    notes: str = ""


class CustomRulebookInput(BaseModel):
    zip_code: str = Field(..., min_length=3, max_length=12)
    name: str = Field(default="Custom Municipality", min_length=2, max_length=80)
    region: str = Field(default="US", max_length=40)
    accepts_curbside_compost: bool = False
    accepts_pla_in_compost: bool = False
    accepts_soiled_paper_in_compost: bool = False
    accepts_glass_curbside: bool = True
    accepts_cartons_recycle: bool = True
    accepts_clean_foil_recycle: bool = True
    mrf_contamination_fee_per_ton: float = Field(default=140.0, ge=0.0, le=1000.0)
    landfill_tipping_fee_per_ton: float = Field(default=110.0, ge=0.0, le=1000.0)


class SplitAction(BaseModel):
    part_id: str
    part_label: str
    bin_stream: BinStream
    instruction: str


class PrepStep(BaseModel):
    step_number: int
    part_id: Optional[str] = None
    action: str
    detail: str


class AuditTraceRule(BaseModel):
    rule_id: str
    part_id: Optional[str] = None
    source: str
    effect: str
    matched_signal: str


class MrfImpact(BaseModel):
    estimated_weight_lbs: float
    diverted_lbs: float
    avoided_contamination_cost_usd: float
    co2e_saved_kg: float
    wish_cycling_trap: bool
    mrf_hazard_category: str


class AuditTrace(BaseModel):
    engine_mode: str
    municipality_id: str
    rulebook_version: str
    detected_material_id: str
    detected_material_label: str
    resin_code: Optional[str] = None
    condition_flags: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    applied_rules: list[AuditTraceRule] = Field(default_factory=list)
    latency_ms: float


class TriageRequest(BaseModel):
    municipality_id: str = Field(default="seattle")
    preset_id: Optional[str] = None
    item_text: Optional[str] = None
    condition: Optional[str] = Field(
        default=None,
        description="Optional condition hint such as 'clean', 'greasy', 'dirty', 'rinsed', 'swollen'",
    )
    custom_rulebook: Optional[CustomRulebookInput] = None
    record_to_ledger: bool = True


class TriageResult(BaseModel):
    triage_id: str
    timestamp: datetime
    municipality_id: str
    municipality_name: str
    item_name: str
    item_category: str
    bin_decision: BinStream
    primary_bin: BinStream
    bin_label: str
    contamination_risk_score: int = Field(ge=0, le=100)
    risk_level: RiskLevel
    summary_headline: str
    why: str
    mrf_reality: str
    split_actions: list[SplitAction] = Field(default_factory=list)
    prep_steps: list[PrepStep] = Field(default_factory=list)
    mrf_impact: MrfImpact
    audit_trace: AuditTrace


class PresetItem(BaseModel):
    id: str
    name: str
    subtitle: str
    category: str
    material_tag: str
    typical_mistake: str
    icon: str
    default_weight_lbs: float
    featured: bool = True


class ConfusionItemStat(BaseModel):
    item_id: str
    item_name: str
    triage_count: int
    avg_contamination_risk: float
    wish_cycling_trap: bool
    avoided_cost_usd: float
    primary_bin: str


class AnalyticsSummary(BaseModel):
    municipality_filter: str
    total_triages: int
    diverted_lbs: float
    landfill_lbs: float
    diversion_rate_pct: float
    avoided_contamination_fines_usd: float
    co2e_saved_kg: float
    high_risk_interceptions: int
    estimated_contamination_reduction_pct: float
    stream_breakdown: dict[str, int]
    top_confusion_items: list[ConfusionItemStat]
    recent_events: list[dict[str, Any]]
