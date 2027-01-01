"""Bounded, read-only assistant. Retrieval never starts Databricks compute."""
from __future__ import annotations

import asyncio
import json
import math
import re
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Dict, List, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.services.assistant_knowledge import KNOWLEDGE, SYSTEM_PROMPT
from app.services.column_mapper import pick, resolve_schema
from app.services.prototype_analytics import finite_number


class ChatTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=2000)
    history: List[ChatTurn] = Field(default_factory=list, max_length=8)
    page: str = Field(default="/", max_length=64)


class ChatResponse(BaseModel):
    answer: str
    engine: Literal["openai", "local"]
    mode: str
    reference_date: str = ""
    exported_at: str = ""
    sources: List[Dict[str, str]] = Field(default_factory=list)
    evidence: List[Dict[str, Any]] = Field(default_factory=list)
    followups: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


def canonical(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def id_key(value: str) -> str:
    match = re.fullmatch(r"(med|sup)[-_ ]*0*(\d+)", value, re.I)
    return f"{match[1].lower()}{int(match[2])}" if match else canonical(value)


def potential_surplus(stock: List[Dict], forecasts: List[Dict], reference: str) -> Dict:
    """Regional gross planning estimate; fail closed on incomplete/duplicate/invalid inputs."""
    result: Dict[str, Any] = {"method": "max(gross_stock - demand_7d - ceil(demand_7d/7), 0)", "positions": [], "unavailable_pairs": 0}
    try:
        expected = {(date.fromisoformat(reference) + timedelta(days=i)).isoformat() for i in range(1, 8)}
    except (ValueError, TypeError):
        result["notice"] = "A valid simulation reference date is required."
        return result
    grouped: Dict[Any, List] = defaultdict(list)
    demand: Dict[Any, List] = defaultdict(list)
    for row in stock:
        grouped[(row.get("medicine_id"), row.get("region"))].append(row)
    for row in forecasts:
        if str(row.get("forecast_date", ""))[:10] in expected:
            demand[(row.get("medicine_id"), row.get("region"))].append(row)
    for pair, rows in grouped.items():
        future = demand[pair]
        values = [finite_number(r.get("predicted_demand")) for r in future]
        stocks = [finite_number(r.get("available_stock")) for r in rows]
        valid = (all(pair) and len(future) == 7 and {str(r.get("forecast_date", ""))[:10] for r in future} == expected
                 and all(v is not None and v >= 0 for v in values + stocks)
                 and all(str(r.get("date", ""))[:10] == reference for r in rows))
        if not valid:
            result["unavailable_pairs"] += 1
            continue
        gross, total = sum(stocks), sum(values)
        buffer = math.ceil(total / 7)
        result["positions"].append({"medicine_id": pair[0], "region": pair[1], "gross_stock": round(gross, 2),
                                    "demand_7d": round(total, 2), "prototype_safety_buffer": buffer,
                                    "potential_surplus": round(max(gross - total - buffer, 0), 2)})
    result["positions"].sort(key=lambda row: -row["potential_surplus"])
    result["notice"] = "Gross prototype estimate. Reservations, expiry eligibility, contracts and incoming stock are not accounted for. Human review required."
    return result


TOPIC_WORDS = {
    "supplier": r"supplier|vendor|sup[-_ ]?\d|qualified",
    "inventory": r"inventory|stock|excess|surplus|warehouse|zyada|jada|bacha|medicine.*kaha",
    "forecast": r"forecast|predict|demand|lag|rolling",
    "disease": r"disease|outbreak|epidemic|\btb\b|dengue|chickenpox|bird.?flu|heatstroke",
    "shortage": r"shortage|stockout|deficit|kami|khatam",
    "transfer": r"transfer|redistribut|donor",
    "expiry": r"expir|wastage|fefo",
    "mlops": r"model|mlops|retrain|rollback|mlflow|wape|xgboost|v[123]",
    "dataops": r"dataops|snapshot|ingest|bronze|silver|gold|quarantine|extract|refresh|databricks|dataset|data.*(?:kaha|where|source)|api",
    "architecture": r"deploy|pipeline|ci.?cd|azure|architecture|team|login|website|project",
}


class AssistantService:
    def __init__(self, settings, data_service):
        self.settings, self.data = settings, data_service

    def capabilities(self):
        return {"engine": "openai" if self.settings.assistant_enabled else "local", "mode": self.data.mode,
                "notice": "Selected dashboard facts and recent messages are sent to OpenAI. Do not enter secrets or patient information." if self.settings.assistant_enabled else "No external AI calls. Answers use local data and documented project rules.",
                "starters": ["Which suppliers need attention?", "Where do we have potential excess stock?", "Which medicines face a shortage?", "Explain this project and its pages"]}

    def _rows(self, schema, table, fields):
        rows, columns, error = self.data.db.fetch_table_rows(schema, table, limit=10000)
        if error:
            return []
        mapping = resolve_schema(columns, fields)
        return [{key: pick(row, mapping, key) for key in fields} for row in rows]

    def ground(self, request: ChatRequest):
        text = request.message.lower()
        topics = [key for key, pattern in TOPIC_WORDS.items() if re.search(pattern, text)]
        if not topics:
            # Short follow-ups use the last user question, never an assistant-invented entity.
            previous = next((h.content for h in reversed(request.history) if h.role == "user"), "")
            topics = [key for key, pattern in TOPIC_WORDS.items() if re.search(pattern, previous.lower())]
        if not topics:
            topics = [next((key for key, (_, path, _) in KNOWLEDGE.items() if path == request.page), "overview")]
        context: Dict[str, Any] = {"mode": self.data.mode, "synthetic_data": True, "advisory_only": True, "facts": {}}
        sources = [{"label": KNOWLEDGE[key][0], "href": KNOWLEDGE[key][1]} for key in topics]
        fallback, evidence, warnings = [], [], []
        # Include concise knowledge of every page so cross-page/project questions remain answerable.
        context["project_knowledge"] = {key: value[2] for key, value in KNOWLEDGE.items()}
        project_tour = bool(re.search(r"each page|all pages|pages|tabs|kaise use|how.*use|project.*(?:explain|kya)|explain.*project", text))
        if project_tour:
            sources = [{"label": title, "href": path} for title, path, _ in KNOWLEDGE.values()]
            context["project_tour"] = True
        if self.data.is_live:
            warnings.append("Chat does not query live SQL or start compute. Open the relevant dashboard page for live figures.")
            return context, sources, evidence, warnings, "\n\n".join(KNOWLEDGE[t][2] for t in topics)
        filters = self.data.get_filters()
        context.update(reference_date=filters.provenance.reference_date, exported_at=filters.provenance.exported_at)
        explicit = re.findall(r"\b(?:MED|SUP)[-_ ]*\d+\b", request.message, re.I)
        previous = next((h.content for h in reversed(request.history) if h.role == "user"), "")
        # Carry a named ID only for a follow-up; a fresh, explicit subject resets it.
        followup = bool(re.search(r"\b(it|that|this|same|uska|iska|aur|what about|and in)\b", text))
        ids = explicit or (re.findall(r"\b(?:MED|SUP)[-_ ]*\d+\b", previous, re.I) if followup else [])
        known = {id_key(i): i for i in filters.medicines + filters.suppliers}
        unknown = [i for i in ids if id_key(i) not in known]
        if unknown:
            context["unknown_entities"] = unknown
            context["valid_examples"] = filters.medicines[:3] + filters.suppliers[:3]
            return context, sources, [], warnings, f"I couldn't find {', '.join(unknown)} in this dataset. Use a valid medicine or supplier ID, for example {', '.join(context['valid_examples'])}."
        medicines = [known[id_key(i)] for i in ids if i.upper().startswith("MED")]
        suppliers = [known[id_key(i)] for i in ids if i.upper().startswith("SUP")]
        aliases = {"bangalore": "Bengaluru", "bombay": "Mumbai"}
        region = next((r for r in filters.regions if r.lower() in text), None)
        region = region or next((target for alias, target in aliases.items() if alias in text and target in filters.regions), None)
        context["scope"] = {"medicines": medicines, "suppliers": suppliers, "region": region}
        if len(medicines) > 1:
            warnings.append("For exact medicine-specific totals, ask about one medicine ID at a time. Multi-medicine page summaries below cover all medicines in the selected region.")
            context["scope"]["summary_scope"] = "All medicines in selected region; individual surplus rows are filtered to the requested IDs."
        warehouse = next((w for w in filters.warehouses if re.search(r"(?<![a-z0-9])" + re.escape(w.lower()) + r"(?![a-z0-9])", text)), None)
        if warehouse:
            context["scope"]["warehouse"] = warehouse
            warnings.append("Potential surplus is evaluated at medicine-region level, not warehouse level. Warehouse stock figures alone do not establish transferable surplus.")
        for topic in topics:
            med = medicines[0] if len(medicines) == 1 else None
            result = None
            if topic == "supplier":
                result = self.data.get_suppliers().model_dump()
                records = result["records"]
                if medicines and self.data.mode == "snapshot":
                    relations = self._rows("silver", "suppliers", ["supplier_id", "medicine_id"])
                    supplied = {r["supplier_id"] for r in relations if r["medicine_id"] in medicines}
                    records = [r for r in records if r["supplier_id"] in supplied]
                if suppliers:
                    records = [r for r in records if r["supplier_id"] in suppliers]
                if region:
                    warnings.append("Supplier scores cover global medicine-supplier relationships; source data does not establish service availability in the requested region.")
                records = sorted(records, key=lambda r: -r.get("risk_score", 0))
                context["facts"][topic] = {"records": records[:10], "scope_note": "Global supplier relationships; regional availability is unknown."}
                for row in records[:5]:
                    evidence.append({"label": row["supplier_id"], "value": f"{row['risk_level']} risk", "detail": f"OTD {row.get('on_time_rate_pct')}% · lead {row.get('lead_time_days')} days"})
                    fallback.append(f"**{row['supplier_id']} — {row['risk_level']} operational risk**\nAverage on-time delivery: {row.get('on_time_rate_pct')}%. Average lead: {row.get('lead_time_days')} days.\n{'; '.join(reason for reason in row.get('risk_reasons', []) if not reason.startswith('Within prototype')) or 'No scored risk flags.'}\nRisk retains the worst medicine-supplier relationship; displayed delivery and lead figures are averages. Qualification is prototype metadata, not audit approval.")
                if re.search(r"logic|rule|threshold|score|formula|kaise|how.*work", text):
                    fallback.append(KNOWLEDGE["supplier"][2])
            elif topic == "inventory":
                result = self.data.get_inventory(medicine_id=med, region=region, warehouse_id=warehouse).model_dump()
                context["facts"][topic] = {"summary": result["summary"], "planning": {k: v for k, v in result["planning"].items() if k != "positions"}, "planning_positions": result["planning"].get("positions", [])[:8], "records": result["records"][:8]}
                if self.data.mode == "snapshot":
                    stock = self._rows("silver", "inventory", ["medicine_id", "region", "available_stock", "date"])
                    future = self._rows("gold", "demand_forecasts", ["medicine_id", "region", "forecast_date", "predicted_demand"])
                    stock = [r for r in stock if (not medicines or r["medicine_id"] in medicines) and (not region or r["region"] == region)]
                    surplus = potential_surplus(stock, future, context["reference_date"])
                    surplus["total_evaluable_pairs"] = len(surplus["positions"])
                    surplus["positive_pairs"] = sum(r["potential_surplus"] > 0 for r in surplus["positions"])
                    surplus["positions"] = surplus["positions"][:8]
                    context["facts"]["potential_surplus"] = surplus
                    for row in surplus["positions"][:5]:
                        evidence.append({"label": f"{row['medicine_id']} · {row['region']}", "value": f"{row['potential_surplus']:,.0f} potential surplus", "detail": f"Gross {row['gross_stock']:,.0f} − 7-day demand {row['demand_7d']:,.0f} − buffer {row['prototype_safety_buffer']:,}"})
                        fallback.append(f"{row['medicine_id']} in {row['region']}: potential gross surplus {row['potential_surplus']:,.0f} units (stock {row['gross_stock']:,.0f} − demand {row['demand_7d']:,.0f} − buffer {row['prototype_safety_buffer']:,}).")
                    if not surplus["positions"]:
                        fallback.append("Potential surplus is unavailable: complete valid stock and seven future forecast days are required.")
                    warnings.append(surplus["notice"])
                    if surplus["unavailable_pairs"]:
                        warnings.append(f"Surplus unavailable for {surplus['unavailable_pairs']} medicine-region pairs with incomplete or invalid inputs.")
                else:
                    fallback.append(f"Generated demo inventory: {result['summary'].get('total_available_stock')} gross units. Excess-stock estimation requires the Databricks snapshot's complete seven-day forecasts.")
            else:
                methods = {"forecast": lambda: self.data.get_forecasts(medicine_id=med, region=region),
                           "shortage": lambda: self.data.get_shortages(medicine_id=med, region=region),
                           "transfer": lambda: self.data.get_transfers(medicine_id=med, region=region),
                           "expiry": lambda: self.data.get_expiry(medicine_id=med, region=region),
                           "mlops": self.data.get_monitoring, "dataops": self.data.get_data_quality,
                           "overview": self.data.get_overview}
                if topic in methods:
                    result = methods[topic]().model_dump()
                    facts = {k: v for k, v in result.items() if k in {"summary", "kpis", "methodology_note", "model_health", "governance"}}
                    for key in ("records", "forecasts", "degradation_alerts", "surge_comparison", "retraining_decisions"):
                        if key in result:
                            facts[key] = result[key][:8]
                    context["facts"][topic] = facts
                if topic in {"shortage", "expiry", "transfer", "forecast"} and result:
                    summary = result.get("summary", {})
                    fallback.append(KNOWLEDGE[topic][2] + "\n\nCurrent page summary: " + "; ".join(f"{k.replace('_', ' ')}: {v if v is not None else 'unknown'}" for k, v in summary.items() if not isinstance(v, (list, dict))))
                else:
                    fallback.append(KNOWLEDGE[topic][2])
            if result:
                warnings.extend(result.get("warnings", []))
                if topic != "supplier" and topic != "inventory":
                    summary = result.get("summary", result.get("kpis", {}))
                    for label, value in list(summary.items())[:4]:
                        if isinstance(value, (str, int, float)):
                            evidence.append({"label": label.replace("_", " "), "value": str(value), "detail": KNOWLEDGE[topic][0]})
        context["limitations"] = warnings
        if project_tour:
            fallback = ["**PharmaShield is a read-only supply-chain planning prototype.** Start with Overview, then use a medicine/region filter on the relevant page. All current data is synthetic. Recommendations need human review.\n\n" + "\n".join([
                "• Executive Overview: stock, demand and risk at a glance.",
                "• Demand Forecasting: historical demand and the next seven simulation days.",
                "• Disease-aware Demand: official outbreak records and isolated synthetic-sales experiments.",
                "• Shortage Intelligence: projected deficits by medicine and region.",
                "• Inventory Management: warehouse stock and labelled buffer/reorder estimates.",
                "• Redistribution: proposed transfers awaiting approval.",
                "• Expiry Intelligence: batches projected to expire before use.",
                "• Supplier Intelligence: delivery reliability, lead times and operational risk.",
                "• DataOps: table counts, pipeline layers and data availability.",
                "• MLOps: model monitoring, retraining and rollback evidence.",
                "• Architecture: system design and notebook/data flow.",
            ]) + "\n\nUse the page links below. Ask with an ID for specific records, e.g. 'SUP-001 acha hai?' or 'MED-003 excess stock?'."]
        if not fallback:
            fallback = ["No matching records are available for that selection. Try a different medicine or supplier ID."]
        return context, sources, evidence[:8], list(dict.fromkeys(warnings)), "\n\n".join(fallback)

    async def answer(self, request: ChatRequest) -> ChatResponse:
        context, sources, evidence, warnings, local_answer = await asyncio.to_thread(self.ground, request)
        engine, answer = "local", local_answer
        if self.settings.assistant_enabled and not context.get("unknown_entities"):
            payload = {"model": self.settings.assistant_model, "instructions": SYSTEM_PROMPT, "store": False,
                       "max_output_tokens": 1200,
                       "input": [{"role": turn.role, "content": turn.content} for turn in request.history] +
                                [{"role": "user", "content": json.dumps({"question": request.message, "evidence": context}, ensure_ascii=False, default=str)}]}
            try:
                async with httpx.AsyncClient(timeout=35.0, follow_redirects=False) as client:
                    response = await client.post("https://api.openai.com/v1/responses", json=payload,
                                                 headers={"Authorization": f"Bearer {self.settings.openai_api_key}"})
                    response.raise_for_status()
                    body = response.json()
                answer = "\n".join(part["text"] for item in body.get("output", []) if item.get("type") == "message"
                                   for part in item.get("content", []) if part.get("type") == "output_text" and isinstance(part.get("text"), str)).strip()
                if not answer or body.get("status") != "completed":
                    raise ValueError("Incomplete provider response")
                answer, engine = answer[:10000], "openai"
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                answer = local_answer
                warnings.insert(0, "OpenAI is unavailable. Showing the local data guide; check server-side API access, billing and model configuration.")
        elif not self.settings.assistant_enabled:
            warnings.insert(0, "Local data guide: answers follow documented rules and available records. Complex or ambiguous questions may need a more specific ID or topic.")
        return ChatResponse(answer=answer, engine=engine, mode=context["mode"], reference_date=context.get("reference_date") or "",
                            exported_at=context.get("exported_at") or "", sources=sources, evidence=evidence,
                            warnings=warnings, followups=["Which suppliers need attention?", "Where is potential excess stock?", "Explain model retraining and rollback"])
