"""Facility Contamination & Municipal Diversion Analytics Ledger."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from app.classifier import triage_item
from app.models import (
    AnalyticsSummary,
    BinStream,
    ConfusionItemStat,
    TriageRequest,
    TriageResult,
)


class DiversionLedger:
    """Tracks triaged waste items, diverted weight, avoided MRF fines, and confusion hotspots."""

    def __init__(self, seed: bool = True) -> None:
        self._events: list[dict[str, Any]] = []
        if seed:
            self._seed_pilot_data()

    def _seed_pilot_data(self) -> None:
        """Seed realistic multi-city municipal pilot events so dashboards start meaningful."""
        now = datetime.now(timezone.utc)
        pilot_samples: list[tuple[str, str, int]] = [
            ("seattle", "greasy_pizza_box", 42),
            ("seattle", "pla_compostable_cup", 38),
            ("seattle", "lithium_battery", 35),
            ("seattle", "hdpe_jug", 31),
            ("seattle", "dirty_yogurt_tub", 28),
            ("seattle", "chip_bag", 24),
            ("san_francisco", "greasy_pizza_box", 21),
            ("san_francisco", "pla_compostable_cup", 19),
            ("san_francisco", "hdpe_jug", 17),
            ("san_francisco", "glass_pasta_jar", 15),
            ("austin", "pla_compostable_cup", 13),
            ("austin", "greasy_pizza_box", 11),
            ("austin", "dirty_yogurt_tub", 9),
            ("austin", "chip_bag", 8),
            ("nyc", "lithium_battery", 7),
            ("nyc", "pla_compostable_cup", 6),
            ("nyc", "plastic_film_bag", 5),
            ("nyc", "dirty_yogurt_tub", 4),
            ("nyc", "hdpe_jug", 3),
            ("seattle", "coffee_cup", 2),
        ]
        for muni_id, preset_id, minutes_ago in pilot_samples:
            result = triage_item(
                TriageRequest(
                    municipality_id=muni_id,
                    preset_id=preset_id,
                    record_to_ledger=False,
                ),
                engine_mode="pilot_seed_v1",
            )
            result.timestamp = now - timedelta(minutes=minutes_ago)
            self.record(result)

    def clear(self) -> None:
        """Clear all recorded triage events (useful for isolated tests)."""
        self._events.clear()

    def record(self, result: TriageResult) -> dict[str, Any]:
        """Append a triage result to the municipal diversion ledger."""
        landfill_lbs = round(
            max(0.0, result.mrf_impact.estimated_weight_lbs - result.mrf_impact.diverted_lbs),
            3,
        )
        entry = {
            "triage_id": result.triage_id,
            "timestamp": result.timestamp.isoformat(),
            "municipality_id": result.municipality_id,
            "municipality_name": result.municipality_name,
            "item_id": result.audit_trace.detected_material_id,
            "item_name": result.item_name,
            "item_category": result.item_category,
            "bin_decision": result.bin_decision.value,
            "primary_bin": result.primary_bin.value,
            "contamination_risk_score": result.contamination_risk_score,
            "risk_level": result.risk_level.value,
            "estimated_weight_lbs": result.mrf_impact.estimated_weight_lbs,
            "diverted_lbs": result.mrf_impact.diverted_lbs,
            "landfill_lbs": landfill_lbs,
            "avoided_contamination_cost_usd": result.mrf_impact.avoided_contamination_cost_usd,
            "co2e_saved_kg": result.mrf_impact.co2e_saved_kg,
            "wish_cycling_trap": result.mrf_impact.wish_cycling_trap,
            "mrf_hazard_category": result.mrf_impact.mrf_hazard_category,
        }
        self._events.append(entry)
        return entry

    def get_events(self, municipality_id: str = "all") -> list[dict[str, Any]]:
        if not municipality_id or municipality_id == "all":
            return list(self._events)
        target = municipality_id.strip().lower()
        return [e for e in self._events if e["municipality_id"].lower() == target]

    def summarize(self, municipality_id: str = "all") -> AnalyticsSummary:
        events = self.get_events(municipality_id)
        total_triages = len(events)
        diverted_lbs = round(sum(e["diverted_lbs"] for e in events), 3)
        landfill_lbs = round(sum(e["landfill_lbs"] for e in events), 3)
        total_lbs = diverted_lbs + landfill_lbs
        diversion_rate_pct = round((diverted_lbs / total_lbs) * 100.0, 1) if total_lbs > 0 else 0.0
        avoided_fines = round(sum(e["avoided_contamination_cost_usd"] for e in events), 2)
        co2e_saved = round(sum(e["co2e_saved_kg"] for e in events), 3)

        high_risk_interceptions = sum(
            1 for e in events if e["contamination_risk_score"] >= 60 or e["wish_cycling_trap"]
        )
        # Modeled contamination reduction against the 25% US residential baseline
        estimated_reduction_pct = (
            round(min(18.5, (high_risk_interceptions / total_triages) * 19.0), 1)
            if total_triages > 0
            else 0.0
        )

        stream_breakdown: dict[str, int] = {
            BinStream.RECYCLE.value: 0,
            BinStream.COMPOST.value: 0,
            BinStream.TRASH.value: 0,
            BinStream.HAZMAT.value: 0,
            BinStream.SPLIT.value: 0,
        }
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for e in events:
            stream_breakdown[e["bin_decision"]] = stream_breakdown.get(e["bin_decision"], 0) + 1
            grouped[e["item_id"]].append(e)

        confusion_stats: list[ConfusionItemStat] = []
        for item_id, group in grouped.items():
            avg_risk = round(sum(g["contamination_risk_score"] for g in group) / len(group), 1)
            total_cost = round(sum(g["avoided_contamination_cost_usd"] for g in group), 2)
            confusion_stats.append(
                ConfusionItemStat(
                    item_id=item_id,
                    item_name=group[-1]["item_name"],
                    triage_count=len(group),
                    avg_contamination_risk=avg_risk,
                    wish_cycling_trap=any(g["wish_cycling_trap"] for g in group),
                    avoided_cost_usd=total_cost,
                    primary_bin=group[-1]["bin_decision"],
                )
            )

        # Rank by contamination impact (wish-cycling risk * frequency)
        confusion_stats.sort(
            key=lambda x: (x.wish_cycling_trap, x.avg_contamination_risk * x.triage_count, x.avoided_cost_usd),
            reverse=True,
        )

        recent = list(reversed(events[-12:]))

        return AnalyticsSummary(
            municipality_filter=municipality_id or "all",
            total_triages=total_triages,
            diverted_lbs=diverted_lbs,
            landfill_lbs=landfill_lbs,
            diversion_rate_pct=diversion_rate_pct,
            avoided_contamination_fines_usd=avoided_fines,
            co2e_saved_kg=co2e_saved,
            high_risk_interceptions=high_risk_interceptions,
            estimated_contamination_reduction_pct=estimated_reduction_pct,
            stream_breakdown=stream_breakdown,
            top_confusion_items=confusion_stats[:8],
            recent_events=recent,
        )

    def export_csv(self, municipality_id: str = "all") -> str:
        """Export municipal diversion & contamination audit log as RFC 4180 CSV."""
        events = self.get_events(municipality_id)
        fieldnames = [
            "triage_id",
            "timestamp",
            "municipality_id",
            "municipality_name",
            "item_id",
            "item_name",
            "item_category",
            "bin_decision",
            "primary_bin",
            "contamination_risk_score",
            "risk_level",
            "estimated_weight_lbs",
            "diverted_lbs",
            "landfill_lbs",
            "avoided_contamination_cost_usd",
            "co2e_saved_kg",
            "wish_cycling_trap",
            "mrf_hazard_category",
        ]
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for row in events:
            writer.writerow({k: row.get(k, "") for k in fieldnames})
        return buf.getvalue()

    def export_json_payload(self, municipality_id: str = "all") -> dict[str, Any]:
        """Export full municipal audit package (summary + raw ledger events) as JSON."""
        summary = self.summarize(municipality_id)
        events = self.get_events(municipality_id)
        return {
            "schema_version": "binsight-municipal-audit/1.0",
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "municipality_filter": municipality_id or "all",
            "summary": summary.model_dump(),
            "events": events,
        }


ledger = DiversionLedger(seed=True)
