"""Slot telemetry normalization shared with the central pull scheduler."""

from __future__ import annotations

import time


class SlotNormalizer:
    """Map versioned llama.cpp slot responses to the dashboard schema."""

    def __init__(self):
        self.previous: dict[tuple[str, int | str], tuple[str | int | None, float, int, int]] = {}

    def normalize(
        self, payload, model_name: str | None = None, now: float | None = None,
    ) -> list[dict]:
        slots = payload.get("slots", payload) if isinstance(payload, dict) else payload
        if not isinstance(slots, list):
            raise ValueError("Slots-Antwort muss eine Liste sein")
        now = time.monotonic() if now is None else now
        result = []
        for slot in slots[:64]:
            if not isinstance(slot, dict):
                continue
            timings = slot.get("timings") or {}
            if not isinstance(timings, dict):
                timings = {}
            next_token = slot.get("next_token") or []
            next_values = next_token[0] if isinstance(next_token, list) and next_token and isinstance(next_token[0], dict) else {}
            n_prompt = slot.get("n_prompt_tokens")
            n_processed = slot.get("n_prompt_tokens_processed")
            n_decoded = next_values.get("n_decoded", slot.get("n_decoded"))
            slot_id = slot.get("id", slot.get("id_slot", "unknown"))
            if not isinstance(slot_id, (int, str)):
                slot_id = str(slot_id)
            task_id = slot.get("id_task")
            rates_key = (str(model_name or ""), slot_id)
            prompt_rate = timings.get("prompt_per_second")
            generation_rate = timings.get("predicted_per_second")
            old = self.previous.get(rates_key)
            if old and old[0] == task_id and now > old[1]:
                elapsed = now - old[1]
                if isinstance(n_processed, (int, float)) and n_processed >= old[2]:
                    prompt_rate = (n_processed - old[2]) / elapsed
                if isinstance(n_decoded, (int, float)) and n_decoded >= old[3]:
                    generation_rate = (n_decoded - old[3]) / elapsed
            if isinstance(n_processed, (int, float)) and isinstance(n_decoded, (int, float)):
                self.previous[rates_key] = (task_id, now, int(n_processed), int(n_decoded))
            processing_value = slot.get("is_processing")
            processing = processing_value is True
            if processing_value is False:
                state = "idle"
            elif processing_value is not True:
                state = None
            elif isinstance(n_decoded, (int, float)) and n_decoded > 0:
                state = "generating"
            elif isinstance(n_prompt, (int, float)) and isinstance(n_processed, (int, float)) and n_processed < n_prompt:
                state = "prefill"
            else:
                state = "generating"
            result.append({
                "model": model_name or slot.get("model") or slot.get("model_alias"),
                "slot_id": slot_id,
                "task_id": task_id,
                "state": state,
                "is_processing": processing_value,
                "context_tokens": slot.get("n_ctx"),
                "prompt_tokens": n_prompt,
                "prompt_tokens_processed": n_processed,
                "cached_tokens": slot.get("n_prompt_tokens_cache"),
                "generated_tokens": n_decoded,
                "prompt_tokens_per_second": prompt_rate,
                "generation_tokens_per_second": generation_rate,
            })
        return result
