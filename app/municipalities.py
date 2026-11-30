"""Municipal waste & recycling rulebooks with real-world MRF overrides."""

from __future__ import annotations

from typing import Optional

from app.models import CustomRulebookInput, MunicipalityRulebook

MUNICIPALITIES: dict[str, MunicipalityRulebook] = {
    "seattle": MunicipalityRulebook(
        id="seattle",
        name="Seattle, WA",
        region="Pacific Northwest",
        agency="Seattle Public Utilities (SPU)",
        zip_prefixes=["981"],
        stream_type="single_stream",
        accepts_curbside_compost=True,
        accepts_pla_in_compost=True,
        accepts_soiled_paper_in_compost=True,
        accepts_glass_curbside=True,
        accepts_cartons_recycle=True,
        accepts_clean_foil_recycle=True,
        requires_cap_on_bottles=True,
        mrf_contamination_fee_per_ton=145.0,
        landfill_tipping_fee_per_ton=165.0,
        baseline_contamination_rate=0.22,
        hazmat_dropoff_note=(
            "Drop off at SPU North or South Transfer Station HHW, or any Seattle Call2Recycle retailer."
        ),
        rulebook_version="2026.1-SPU",
        notes=(
            "Commercial composting via Cedar Grove accepts food-soiled paper and BPI-certified PLA cups. "
            "Plastic film bags are strictly banned from curbside recycling."
        ),
    ),
    "san_francisco": MunicipalityRulebook(
        id="san_francisco",
        name="San Francisco, CA",
        region="Bay Area",
        agency="Recology / SF Environment (Fantastic 3)",
        zip_prefixes=["941"],
        stream_type="single_stream",
        accepts_curbside_compost=True,
        accepts_pla_in_compost=True,
        accepts_soiled_paper_in_compost=True,
        accepts_glass_curbside=True,
        accepts_cartons_recycle=True,
        accepts_clean_foil_recycle=True,
        requires_cap_on_bottles=True,
        mrf_contamination_fee_per_ton=160.0,
        landfill_tipping_fee_per_ton=180.0,
        baseline_contamination_rate=0.20,
        hazmat_dropoff_note=(
            "Place taped household batteries in a clear bag on top of the black bin on collection day "
            "or drop off at SF Recology HHW (501 Tunnel Ave)."
        ),
        rulebook_version="2026.1-SF",
        notes=(
            "Mandatory 3-stream sorting (Blue Recycle, Green Compost, Black Landfill). "
            "Greasy cardboard and BPI-certified compostables belong in Green Compost."
        ),
    ),
    "austin": MunicipalityRulebook(
        id="austin",
        name="Austin, TX",
        region="South Central",
        agency="Austin Resource Recovery (ARR)",
        zip_prefixes=["787"],
        stream_type="single_stream",
        accepts_curbside_compost=True,
        accepts_pla_in_compost=False,
        accepts_soiled_paper_in_compost=True,
        accepts_glass_curbside=True,
        accepts_cartons_recycle=True,
        accepts_clean_foil_recycle=True,
        requires_cap_on_bottles=True,
        mrf_contamination_fee_per_ton=125.0,
        landfill_tipping_fee_per_ton=95.0,
        baseline_contamination_rate=0.27,
        hazmat_dropoff_note=(
            "Drop off lithium batteries at the Austin Recycle & Reuse Drop-off Center (2514 Business Center Dr)."
        ),
        rulebook_version="2026.1-ARR",
        notes=(
            "Austin curbside compost accepts greasy pizza boxes and yard trimmings, "
            "but does NOT accept PLA/bioplastic cups because local windrow composting cannot break them down."
        ),
    ),
    "nyc": MunicipalityRulebook(
        id="nyc",
        name="New York City, NY",
        region="Northeast",
        agency="NYC Dept. of Sanitation (DSNY)",
        zip_prefixes=["100", "101", "102", "103", "104", "111", "112", "113", "114", "116"],
        stream_type="dual_stream",
        accepts_curbside_compost=True,
        accepts_pla_in_compost=False,
        accepts_soiled_paper_in_compost=True,
        accepts_glass_curbside=True,
        accepts_cartons_recycle=True,
        accepts_clean_foil_recycle=True,
        requires_cap_on_bottles=True,
        mrf_contamination_fee_per_ton=175.0,
        landfill_tipping_fee_per_ton=150.0,
        baseline_contamination_rate=0.29,
        hazmat_dropoff_note=(
            "Illegal in curbside bins under NYC law. Drop off at DSNY SAFE Disposal events or any NYC battery retailer."
        ),
        rulebook_version="2026.1-DSNY",
        notes=(
            "Dual-stream recycling: Blue bin for Metal/Glass/Plastic/Cartons, Green bin for Paper/Cardboard. "
            "DSNY Curbside Compost accepts food-soiled paper but rejects PLA bioplastics."
        ),
    ),
}


def build_custom_rulebook(custom: CustomRulebookInput) -> MunicipalityRulebook:
    """Build a MunicipalityRulebook from a custom ZIP + municipal toggles."""
    clean_zip = custom.zip_code.strip()
    label = custom.name.strip() or f"ZIP {clean_zip}"
    if clean_zip and clean_zip not in label:
        display_name = f"{label} ({clean_zip})"
    else:
        display_name = label
    return MunicipalityRulebook(
        id=f"custom-{clean_zip}",
        name=display_name,
        region=custom.region.strip() or "Custom Local Rules",
        agency=f"Local Hauler / MRF Rulebook ({clean_zip})",
        zip_prefixes=[clean_zip[:3]],
        stream_type="single_stream",
        accepts_curbside_compost=custom.accepts_curbside_compost,
        accepts_pla_in_compost=custom.accepts_pla_in_compost if custom.accepts_curbside_compost else False,
        accepts_soiled_paper_in_compost=(
            custom.accepts_soiled_paper_in_compost if custom.accepts_curbside_compost else False
        ),
        accepts_glass_curbside=custom.accepts_glass_curbside,
        accepts_cartons_recycle=custom.accepts_cartons_recycle,
        accepts_clean_foil_recycle=custom.accepts_clean_foil_recycle,
        requires_cap_on_bottles=True,
        mrf_contamination_fee_per_ton=custom.mrf_contamination_fee_per_ton,
        landfill_tipping_fee_per_ton=custom.landfill_tipping_fee_per_ton,
        baseline_contamination_rate=0.25,
        hazmat_dropoff_note=(
            f"Locate a certified Call2Recycle or county HHW drop-off near ZIP {clean_zip}."
        ),
        rulebook_version="2026.1-CUSTOM",
        notes="User-configured municipal rulebook overriding default MRF acceptance criteria.",
    )


def resolve_municipality(
    municipality_id: str,
    custom_rulebook: Optional[CustomRulebookInput] = None,
) -> MunicipalityRulebook:
    """Resolve municipality by ID, ZIP prefix, or custom rulebook override."""
    if custom_rulebook is not None:
        return build_custom_rulebook(custom_rulebook)

    key = (municipality_id or "seattle").strip().lower()
    if key in MUNICIPALITIES:
        return MUNICIPALITIES[key]

    # Try ZIP prefix auto-matching for convenience
    digits = "".join(ch for ch in key if ch.isdigit())
    if len(digits) >= 3:
        prefix = digits[:3]
        for muni in MUNICIPALITIES.values():
            if prefix in muni.zip_prefixes:
                return muni
        return build_custom_rulebook(
            CustomRulebookInput(
                zip_code=digits[:5],
                name=f"ZIP {digits[:5]} Municipal Rulebook",
                accepts_curbside_compost=False,
                accepts_pla_in_compost=False,
                accepts_soiled_paper_in_compost=False,
            )
        )

    raise KeyError(f"Unknown municipality_id: {municipality_id}")


def list_municipalities() -> list[MunicipalityRulebook]:
    """Return all built-in municipal rulebooks."""
    return list(MUNICIPALITIES.values())
