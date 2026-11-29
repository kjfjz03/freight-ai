import unicodedata
from decimal import Decimal, InvalidOperation
from math import ceil


_NUMERIC_FIELDS = {
    "gross_weight_kg",
    "net_weight_kg",
    "total_amount",
    "number_of_packages",
}


def _normalize_value(field: str, value):
    if value is None:
        return None

    if field in _NUMERIC_FIELDS:
        try:
            normalized = Decimal(str(value)).normalize()
        except InvalidOperation as exc:
            raise ValueError(
                f"Expected a numeric value for {field}: {value!r}"
            ) from exc
        if not normalized.is_finite():
            raise ValueError(f"Expected a finite numeric value for {field}.")
        return normalized

    normalized = unicodedata.normalize("NFKC", str(value)).casefold()
    return "".join(character for character in normalized if character.isalnum())


def _ratio(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return round(numerator / denominator, 4)


def _f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None or precision + recall == 0:
        return None
    return round(2 * precision * recall / (precision + recall), 4)


def _percentile_95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, ceil(0.95 * len(ordered)) - 1)
    return round(ordered[index], 2)


def evaluate_prediction_records(records: list[dict]) -> dict:
    """Score extracted fields, discrepancy alerts, evidence, and latency."""

    if not records:
        raise ValueError("Evaluation requires at least one prediction record.")

    field_totals = {
        "cmr": {"correct": 0, "total": 0},
        "invoice": {"correct": 0, "total": 0},
    }
    true_positives = 0
    false_positives = 0
    false_negatives = 0
    supported_citations = 0
    citation_count = 0
    latencies = []
    record_summaries = []

    for record in records:
        record_id = record["record_id"]
        expected = record["expected"]
        prediction = record["prediction"]

        per_record_fields = {}
        for document_type in ("cmr", "invoice"):
            expected_fields = expected.get(document_type, {})
            predicted_fields = prediction.get(document_type, {})
            correct = 0
            total = 0

            for field, expected_value in expected_fields.items():
                if field not in predicted_fields:
                    raise ValueError(
                        f"{record_id}: prediction is missing "
                        f"{document_type}.{field}"
                    )
                total += 1
                if _normalize_value(field, expected_value) == _normalize_value(
                    field,
                    predicted_fields[field],
                ):
                    correct += 1

            field_totals[document_type]["correct"] += correct
            field_totals[document_type]["total"] += total
            per_record_fields[document_type] = {
                "correct": correct,
                "total": total,
            }

        expected_discrepancies = set(expected.get("discrepancies", []))
        predicted_discrepancies = {
            comparison["field"]
            for comparison in prediction.get("comparisons", [])
            if comparison.get("status") == "mismatch"
        }

        true_positives += len(expected_discrepancies & predicted_discrepancies)
        false_positives += len(predicted_discrepancies - expected_discrepancies)
        false_negatives += len(expected_discrepancies - predicted_discrepancies)

        for comparison in prediction.get("comparisons", []):
            for document_type in ("cmr", "invoice"):
                evidence = comparison.get(document_type, {})
                if evidence.get("value") is None:
                    continue
                citation_count += 1
                supported_citations += evidence.get("supported_by_ocr") is True

        latency_ms = float(record["latency_ms"])
        if latency_ms < 0:
            raise ValueError(f"{record_id}: latency_ms cannot be negative.")
        latencies.append(latency_ms)

        record_summaries.append({
            "record_id": record_id,
            "field_scores": per_record_fields,
            "expected_discrepancies": sorted(expected_discrepancies),
            "predicted_discrepancies": sorted(predicted_discrepancies),
            "latency_ms": round(latency_ms, 2),
        })

    total_correct = sum(values["correct"] for values in field_totals.values())
    total_fields = sum(values["total"] for values in field_totals.values())
    precision = _ratio(true_positives, true_positives + false_positives)
    recall = _ratio(true_positives, true_positives + false_negatives)

    support_rate = _ratio(supported_citations, citation_count)

    return {
        "documents_evaluated": len(records),
        "field_extraction": {
            "accuracy": _ratio(total_correct, total_fields),
            "correct": total_correct,
            "total": total_fields,
            "by_document_type": {
                document_type: {
                    **values,
                    "accuracy": _ratio(values["correct"], values["total"]),
                }
                for document_type, values in field_totals.items()
            },
        },
        "discrepancies": {
            "precision": precision,
            "recall": recall,
            "f1": _f1(precision, recall),
            "true_positives": true_positives,
            "false_positives": false_positives,
            "false_negatives": false_negatives,
        },
        "evidence": {
            "support_rate": support_rate,
            "unsupported_rate": (
                round(1 - support_rate, 4)
                if support_rate is not None
                else None
            ),
            "supported_citations": supported_citations,
            "cited_values": citation_count,
        },
        "latency_ms": {
            "mean": (
                round(sum(latencies) / len(latencies), 2)
                if latencies
                else None
            ),
            "p95": _percentile_95(latencies),
            "samples": len(latencies),
        },
        "records": record_summaries,
    }
