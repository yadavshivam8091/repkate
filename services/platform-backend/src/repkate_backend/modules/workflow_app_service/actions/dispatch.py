"""The verb dispatcher (§4.4). Every outcome is a receipt: a refusal is an
`ok: false` sentence a person can read, never a status code or provider text.

`open`, `ask` and `view` happen in the browser and are refused if they arrive.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from ..schemas import ActionOut, ActionResultOut, AppRecordOut
from ..spec.contracts import TransformStore
from ..spec.grammar.actions import Binding
from ..spec.grammar.expressions import ItemRef
from ..spec.grammar.facts import SectionFacts
from ..store.ports import StorePort, StoreUnavailable

#: Verbs the frame performs itself; the server has nothing to do with them.
BROWSER_ONLY = frozenset({"open", "ask", "view"})

#: (part, inputs, key suffix) -> run handle. The suffix keeps one run per row
#: of a bulk press apart while the press itself stays one key.
RunPart = Callable[[str, dict[str, Any], str], Awaitable[str]]
Answer = Callable[[str, dict[str, Any]], Awaitable[None]]


class Refused(Exception):
    """A plain business sentence explaining why nothing happened."""


async def dispatch(
    action: str,
    *,
    params: dict[str, Any],
    record: str | None,
    facts: SectionFacts | None,
    store: StorePort | None,
    target: TransformStore | None,
    account_id: str,
    run_part: RunPart,
    answer: Answer,
    key_suffix: str = "",
    refresh: bool = True,
) -> ActionOut:
    """Execute one permitted action. `target` is the section's store half.
    `refresh: False` leaves the rows cache alone — a bulk press clears it once."""
    try:
        if action == "run_part":
            return ActionOut(
                ok=True,
                message=f"{params['part']} started.",
                run_id=await run_part(
                    str(params["part"]), dict(params.get("inputs") or {}), key_suffix
                ),
            )
        if action == "answer":
            interaction = str(params.get("interaction") or "")
            if not interaction:
                raise Refused("There is nothing waiting for an answer on this row.")
            await answer(interaction, {k: v for k, v in params.items() if k != "interaction"})
            return ActionOut(ok=True, message="Answered.")
        if action == "export":
            # No export path exists yet; promising one here would be a lie.
            return ActionOut(ok=False, message="Downloads are coming.")
        if action in BROWSER_ONLY:
            return ActionOut(ok=False, message="That one happens in the browser.")
        if action in ("edit", "move_stage", "add"):
            return await _write(
                action,
                params=params,
                record=record,
                facts=facts,
                store=store,
                target=target,
                account_id=account_id,
                refresh=refresh,
            )
        return ActionOut(ok=False, message="That isn't something this app can do.")
    except Refused as refusal:
        return ActionOut(ok=False, message=str(refusal))
    except StoreUnavailable as exc:
        return ActionOut(ok=False, message=f"{exc}. Nothing was changed.")


async def _write(
    action: str,
    *,
    params: dict[str, Any],
    record: str | None,
    facts: SectionFacts | None,
    store: StorePort | None,
    target: TransformStore | None,
    account_id: str,
    refresh: bool = True,
) -> ActionOut:
    """`edit` / `move_stage` / `add` — the three verbs that write the store."""
    if target is None or store is None:
        raise Refused("This part keeps no records that can be changed here.")
    if action == "add":
        values = _columns(target, dict(params.get("values") or {}), facts)
        if not values:
            raise Refused("Nothing to add.")
        key = await store.add_row(
            target.location, values, account_id=account_id, refresh=refresh
        )
        return ActionOut(ok=True, message="Added.", record=_row(target, key, values))
    if not record:
        raise Refused("Pick a row first.")
    if action == "edit":
        field = str(params.get("field") or "")
        if facts is not None and facts.set_by(field) != "person":
            raise Refused(f"{_label(facts, field)} is filled in by the automation.")
        values = _columns(target, {field: params.get("value")}, facts)
        message = f"{_label(facts, field)} updated."
    else:
        if not target.stage:
            raise Refused("This part keeps no stage to move.")
        if facts is not None and not (facts.stages and facts.stages_set_by == "person"):
            raise Refused("Stages here are set by the automation.")
        stage = params.get("stage")
        if stage in (None, ""):
            raise Refused("Pick a stage first.")
        values = {target.stage: stage}
        message = f"Moved to {stage}."
    updated = await store.update_row(
        target.location, record, values, account_id=account_id, refresh=refresh
    )
    return ActionOut(
        ok=True, message=message, record=_row(target, record, values, updated)
    )


def _columns(target: TransformStore, values: dict[str, Any], facts: SectionFacts | None) -> dict[str, Any]:
    """App field names → store columns; a field people do not own is dropped."""
    out: dict[str, Any] = {}
    for name, value in values.items():
        if not name or (facts is not None and facts.set_by(name) != "person"):
            continue
        out[target.columns.get(name, name)] = value
    return out


def _row(target: TransformStore, key: str | None, values: dict[str, Any], updated: Any = None) -> AppRecordOut | None:
    """The receipt's row: what the store returned, else what we just wrote."""
    from ..service import _store_record  # local: the projection lives with the rest of them

    if updated is not None:
        return _store_record(target, updated)
    if not key:
        return None
    by_column = {column: name for name, column in target.columns.items()}
    return AppRecordOut(
        ref=str(key),
        subject=str(key),
        fields={by_column.get(col, col): value for col, value in values.items()},
    )


def _label(facts: SectionFacts | None, field: str) -> str:
    if facts is not None:
        for column in facts.columns:
            if column.name == field:
                return column.label
    return field or "That field"


# ── Many rows, one press (§4.4 `$selection`) ────────────────────────────────

#: Verb → what happened to a row, for the summary sentence.
_DONE = {"edit": "updated", "move_stage": "moved", "add": "added", "run_part": "started"}
WRITES = frozenset({"edit", "move_stage", "add"})


async def dispatch_many(
    action: str,
    *,
    params: dict[str, Any],
    records: list[str],
    binding: Binding,
    facts: SectionFacts | None,
    store: StorePort | None,
    target: TransformStore | None,
    account_id: str,
    run_part: RunPart,
    answer: Answer,
) -> ActionOut:
    """The same verb over the picked rows. Partial success is the truth: each
    row gets its own receipt and the summary counts both sides."""
    results: list[ActionResultOut] = []
    for record in records:
        per_row = dict(params)
        if action == "run_part":
            per_row["inputs"] = await _row_inputs(
                binding, record, params, store=store, target=target, account_id=account_id
            )
        one = await dispatch(
            action,
            params=per_row,
            record=record,
            facts=facts,
            store=store,
            target=target,
            account_id=account_id,
            run_part=run_part,
            answer=answer,
            key_suffix=f":{record}",
            refresh=False,
        )
        results.append(
            ActionResultOut(record=record, ok=one.ok, message=one.message, run_id=one.run_id)
        )
    if action in WRITES and store is not None and target is not None:
        store.forget(target.location)  # one refresh for the whole press, not one per row
    return ActionOut(
        ok=any(r.ok for r in results),
        message=_summary(action, results),
        results=results,
        run_id=next((r.run_id for r in results if r.run_id), None),
    )


async def _row_inputs(
    binding: Binding,
    record: str,
    params: dict[str, Any],
    *,
    store: StorePort | None,
    target: TransformStore | None,
    account_id: str,
) -> dict[str, Any]:
    """Inputs the browser could not fill for a page button: the `$item` ones are
    read off each row here, so every run carries its own record's values."""
    wanted = {
        name: ref.item
        for name, ref in (getattr(binding.params, "inputs", None) or {}).items()
        if isinstance(ref, ItemRef)
    }
    inputs = dict(params.get("inputs") or {})
    if not wanted:
        return inputs
    row = None
    if store is not None and target is not None:
        row = await store.get_row(target.location, record, account_id=account_id)
    projected = _row(target, record, {}, row) if target is not None else None
    for name, field in wanted.items():
        if field == "key":
            inputs[name] = record
        elif projected is not None:
            inputs[name] = projected.subject if field == "subject" else projected.fields.get(field)
    return inputs


def _summary(action: str, results: list[ActionResultOut]) -> str:
    """"3 of 5 updated. 2 didn't: Google Sheets didn't answer." """
    verb = _DONE.get(action, "done")
    done = [r for r in results if r.ok]
    failed = [r for r in results if not r.ok]
    if not failed:
        return f"{len(done)} {verb}."
    if not done:
        return f"None of the {len(results)} were {verb}: {_reasons(failed)}"
    return f"{len(done)} of {len(results)} {verb}. {len(failed)} didn't: {_reasons(failed)}"


def _reasons(failed: list[ActionResultOut]) -> str:
    """Each distinct refusal once, in the order it first happened."""
    seen: list[str] = []
    for result in failed:
        reason = result.message.removesuffix(" Nothing was changed.").rstrip(".")
        if reason and reason not in seen:
            seen.append(reason)
    return "; ".join(seen) + "."
