"""Снимок поставки и повторный экспорт с решениями оператора."""

import secrets
from dataclasses import dataclass
from io import BytesIO

from b4pn.knowledge.dictionary import config as load_knowledge
from b4pn.knowledge.mappings import catalog_names, load_mappings
from b4pn.storage.preferences import preferences, settings, weights
from b4pn.supply.batch import match_file


@dataclass
class SupplyJob:
    """Снимок поставки: новые запоминания не должны менять уже показанные результаты."""

    token: str
    source: bytes
    column: str
    original_result: bytes
    catalog_version: int
    virtual_only: bool
    mappings: dict
    review_names: set[str]
    ignored: dict
    real_only: bool
    config: tuple

    def export(self, path, choices, report=False):
        if not choices and not report:
            return self.original_result
        output = BytesIO()
        match_file(
            BytesIO(self.source),
            output,
            path,
            self.column,
            choices=choices,
            report=report,
            virtual_only=self.virtual_only,
            mappings=self.mappings,
            ignored=self.ignored,
            real_only=self.real_only,
            config=self.config,
        )
        return output.getvalue()


def start_supply(
    path,
    data,
    column,
    virtual,
    real_only=False,
    session=None,
    progress=None,
    exact_name=None,
    pool_preference=None,
):
    groups = {}
    output = BytesIO()
    mappings = session["mappings"] if session else load_mappings(path)
    ignored = session["ignored"] if session else preferences(path)
    config = session["config"] if session else (settings(path)[1], weights(path), load_knowledge(path))
    if not session and exact_name is not None:
        config[2]["exact_name"] = exact_name
    if not session and pool_preference in ("virtual", "real"):
        config[2]["pool_preference"] = pool_preference
    stats = match_file(
        BytesIO(data),
        output,
        path,
        column,
        groups,
        virtual_only=virtual,
        mappings=mappings,
        ignored=ignored,
        real_only=real_only,
        config=config,
        progress=progress,
    )
    job = SupplyJob(
        secrets.token_hex(12),
        data,
        column,
        output.getvalue(),
        path.stat().st_mtime_ns,
        virtual,
        mappings,
        set(groups),
        ignored,
        real_only,
        config,
    )
    return job, {
        "token": job.token,
        "pnMode": (
            "yes"
            if virtual
            else "real"
            if real_only
            else "prefer-real"
            if len(config) > 2 and config[2].get("pool_preference") == "real"
            else "prefer-virtual"
        ),
        "exactName": config[2].get("exact_name", True) if len(config) > 2 else True,
        "stats": stats,
        "groups": list(groups.values()),
        "catalog": catalog_names(path),
    }
